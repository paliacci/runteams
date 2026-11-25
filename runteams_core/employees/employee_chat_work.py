from runteams_core.foundation.identity.work_identity import principal
"""SDK employee assignments in the existing device task/run ledger.

An assignment freezes a complete source reference and runtime package, never an
employee row. Execution consumes the original Chat handler and its native SDK
permissions. Unknown/started admissions are inspected, never automatically sent
again. Existing pipeline and compiled release execution is unchanged.
"""
from runteams_core.employees import employee_work_contracts
from runteams_core.employees import employee_acquisition_refs
from runteams_core.assets import rented_references
import json
from pathlib import Path

from runteams_core.storage import device_data
from runteams_core.foundation.contracts import ContractError
from runteams_core.employees.employee_references import checked_reference, same
from runteams_core.storage.repository import utc_now


def snapshot(core, identifier, *, include_native=False):
    with core.repository.connect() as c:
        row = c.execute('SELECT snapshot_json FROM workflow_runs WHERE id=?', (identifier,)).fetchone()
    value = json.loads(row[0]) if row else {}
    return value if include_native or value.get('schema') == employee_work_contracts.SCHEMA else None


def catalog(reference, *, limit=100, core=None):
    reference = checked_reference(reference)
    from runteams_core.employees.employee_binding import related_references
    owners=related_references(reference)
    if core is None:
        from runteams_core.work.device_work import database_path
        if not database_path().is_file():
            return []
        from runteams_core.work.device_work_services import current
        core = current()
    with core.repository.connect() as c:
        rows = c.execute('SELECT wr.id,wr.state,wr.snapshot_json,wr.updated_at,t.id AS task_id,t.title '
            'FROM workflow_runs wr JOIN tasks t ON t.id=wr.task_id WHERE t.trashed_at IS NULL '
            'ORDER BY wr.updated_at DESC,wr.id DESC').fetchall()
    from runteams_core.employees.employee_references import matching_references
    with matching_references(owners) as matches:
        return _catalog_rows(rows, matches, core, reference, limit)


def _catalog_rows(rows, matches, core, reference, limit):
    result = []
    for row in rows:
        value = json.loads(row['snapshot_json'])
        owner=value.get('employee_reference')
        belongs=owner and matches(owner)
        if not belongs and value.get('pipeline_work'):
            belongs=any(matches(item['snapshot'].get('employee_reference'))
                for item in value.get('pipeline_history',[]))
        if not owner:
            with core.repository.connect() as connection:
                refs=connection.execute("SELECT rel.source_ref_json FROM workflow_runs wr,json_each(wr.snapshot_json,'$.definition.positions') p JOIN employee_releases rel ON rel.id=json_extract(p.value,'$.employee_release_id') WHERE wr.id=?",(row['id'],)).fetchall()
            belongs=any(matches(native) for item in refs if (native:=json.loads(item[0]).get('native_asset',{}).get('employee_reference')))
        if belongs:
            result.append({'id': row['id'], 'workflow_id': row['id'], 'task_id': row['task_id'],
                'title': row['title'], 'state': row['state'], 'updated_at': row['updated_at'],
                'employee_reference': reference, 'chat_id': value.get('work_chat_id'),
                'storage_scope': 'device'})
            if len(result) >= min(max(int(limit), 1), 500):
                break
    return result


def submit(core, binding, action, source):
    from runteams_core.employees.source_employee_runtime import validate
    package = validate(binding['package'])
    reference = checked_reference(binding['reference'])
    title = str(action.get('title') or '').strip()
    objective = str(action.get('objective') or '').strip()
    if not title or not objective:
        raise ContractError('请提供工作名称和目标。')
    if action.get('employee') not in (None, '', binding['employee']['name']):
        raise PermissionError('当前工作不能更换员工。')
    if action.get('employee_reference') is not None and not same(action['employee_reference'], reference):
        raise PermissionError('当前工作不能更换员工。')
    payload = {key: action.get(key) for key in ('context', 'parameters', 'inputs',
        'module_bindings', 'skill_key') if key in action}
    payload.update(schema='runteams.task-input/v2', objective=objective)
    if isinstance(payload.get('context'),str):payload['context']={'brief':payload['context']}
    if action.get('acceptance'):
        payload.setdefault('context',{})['acceptance']=action['acceptance']
    prior_id=action.get('source_run_id')
    if prior_id is not None:
        if type(prior_id) is not int or prior_id<1:raise ContractError('历史工作引用无效。')
        previous=next((job for job in catalog(reference,core=core,limit=500) if job['id']==prior_id and job['state']=='completed'),None)
        if previous is None:raise PermissionError('请选择这名员工已完成的原工作。')
        # Historical context is selected explicitly. It never becomes a new
        # execution identity or an implicit asset grant.
        payload.setdefault('context',{})['previous_work']={
            'workflow_id':prior_id,'employee_reference':reference,
            'results':results(core,reference,workflow_id=prior_id)['results']}

    for field,default in [('context',{}),('parameters',{}),('inputs',[]),('asset_bindings',{}),('module_bindings',{})]:payload.setdefault(field,default)
    if payload.get('module_bindings') or any(payload['context'].get(field) for field in ('business_event','work_item')):
        raise ContractError('这项共享业务工作尚未接入本机执行。')
    from runteams_core.authoring.definition_contracts import validate_definition
    # Validate integer grant IDs against the user's selection before serializing them.
    from runteams_core.employees.employee_context import current
    bindings, files = current().prepare_task_references(action,source,core=core)
    payload['asset_bindings'] = {key: str(value) for key, value in bindings.items()}
    payload = validate_definition('task_payload', payload)
    if payload.get('skill_key'):
        from runteams_core.employees.source_employee_runtime import units, package_asset
        selected=next((unit for unit in units(package_asset(package)) if unit['key']==payload['skill_key']),None)
        if selected is None:raise ContractError('所选工作不属于当前员工运行包。')
        from jsonschema import Draft202012Validator
        errors=list(Draft202012Validator(selected['input_schema']).iter_errors(payload['parameters']))
        if errors:raise ContractError('工作输入不符合技能声明：'+errors[0].message)
    payload['inputs'].extend({'name': item['name'], 'asset_grant_id': str(item['grant_id'])} for item in files)
    dedupe = str(action.get('dedupe_key') or '').strip()
    return _admit(core, binding, package, title, payload, source, dedupe)


def admit_rerun(core, reference, package, title, payload, link):
    from runteams_core.authoring.definition_contracts import validate_definition
    from runteams_core.employees.source_employee_runtime import employee, package_asset, validate_parameters
    payload = validate_definition('task_payload', payload)
    if payload.get('module_bindings') or any(payload.get('context', {}).get(key) for key in ('business_event', 'work_item')):
        raise ContractError('这项共享业务工作尚未接入本机执行。')
    if payload.get('skill_key'):
        validate_parameters(package_asset(package), payload['skill_key'], payload.get('parameters', {}))
    binding = {'reference': reference, 'employee': employee(package)}
    _, effect = _admit(core, binding, package, title, payload, {}, '', rerun=link)
    return effect['run_card']


def _admit(core, binding, package, title, payload, source, dedupe, *, rerun=None,
           repeat_order=None, prepare_inputs=None):
    reference = binding['reference']
    with core.repository.connect() as c:
        if rerun is not None:
            from runteams_core.automation.automation_rerun import receipt
            c.execute('BEGIN IMMEDIATE')
            previous_run = receipt(c, rerun)
            if previous_run is not None:
                return _effect(binding, previous_run['title'], previous_run['task_id'], previous_run['workflow_id'])
        if dedupe:
            for row in c.execute('SELECT wr.id,wr.task_id,wr.snapshot_json,t.title FROM workflow_runs wr '
                    'JOIN tasks t ON t.id=wr.task_id WHERE t.opportunity_key=?', (dedupe,)):
                previous = json.loads(row['snapshot_json'])
                if previous.get('employee_reference') and same(previous['employee_reference'], reference):
                    return _effect(binding, row['title'], row['task_id'], row['id'])
        now = utc_now()
        from runteams_core.agents.language_policy import snapshot as language_snapshot
        frozen = {'language_policy': language_snapshot(source.get('language_policy')), 'schema': employee_work_contracts.SCHEMA, 'employee_reference': reference, 'package': package,
            'employee': {key: binding['employee'][key] for key in ('name', 'avatar')},
            'name': binding['employee']['name'], 'definition': {'positions': [], 'edges': []},
            'source': {'chat_id': source.get('chat_id'), 'actor_id': principal(device_data.identity())}}
        if rerun is not None:
            frozen['rerun'] = {key: rerun[key] for key in ('source_run_key', 'knowledge')}
        if repeat_order is not None:
            frozen['repeat_order'] = repeat_order
        from runteams_core.configuration.employee_configuration import for_package
        from runteams_core.employees.source_employee_runtime import package_asset
        if package_asset(package)['employee'].get('configuration'):
            frozen['configuration'] = for_package(package).snapshot()
        from runteams_core.conversations.conversation_folders import frozen_reference
        folder_reference = frozen_reference(source['chat_id']) if source.get('chat_id') else None
        if folder_reference:
            frozen['work_folder'] = folder_reference
        task = c.execute('INSERT INTO tasks(pipeline_id,employee_id,employee_reference,opportunity_key,title,payload_json,state,'
            'pipeline_snapshot_json,created_at,updated_at) VALUES(NULL,NULL,?,?,?,?,?,?,?,?)',
            (json.dumps(reference,sort_keys=True,separators=(',',':')),dedupe or None, title, json.dumps(payload), 'ready', json.dumps(frozen), now, now)).lastrowid
        if prepare_inputs is not None:
            payload = prepare_inputs(task)
            c.execute('UPDATE tasks SET payload_json=? WHERE id=?', (json.dumps(payload), task))
        run = c.execute('INSERT INTO workflow_runs(task_id,state,available_at,cursor_key,snapshot_json,created_at,updated_at) '
            'VALUES(?,?,?,?,?,?,?)', (task, 'ready', now, 'employee', json.dumps(frozen), now, now)).lastrowid
        core.repository.event('task:'+str(task), 'task.created', {'task_id': task,
            'employee_reference': reference, 'title': title}, connection=c)
        core.repository.event('workflow_run:'+str(run), 'workflow.created', {'task_id': task,
            'employee_reference': reference}, connection=c)
        if rerun is not None:
            from runteams_core.automation.automation_rerun import record
            record(core, c, rerun, run, task, title)
    return _effect(binding, title, task, run)


def _effect(binding, title, task, run):
    return '已交给「{}」处理「{}」'.format(binding['employee']['name'], title), {
        'run_card': {'workflow_id': run, 'task_id': task, 'title': title, 'state': 'ready',
                     'storage_scope': 'device', 'employee_reference': binding['reference']}}


def execute(core, identifier, frozen, runtime=None):
    if not frozen.get('pipeline_work'):
        return _execute(core, identifier, frozen, runtime)
    # Source pipeline stages use this exact employee runner. Pre-send failures
    # block the admitted work; an already sent/unknown turn is never replayed.
    from runteams_core.pipelines import source_pipeline_control as control
    from runteams_core.pipelines.source_pipeline_flow import RecoveryPending
    token = control.begin_execution(core, identifier)
    if token is None:
        control.settle_pause(core, frozen['pipeline_work']['reference'])
        return core.workflow(identifier)['state']
    try:
        from runteams_core.pipelines.source_pipeline_work import verify_context
        verify_context(frozen['pipeline_work'], frozen['package'], read_build=True)
        if frozen.get('configuration') is not None:
            from runteams_core.configuration.employee_configuration import validate_snapshot
            validate_snapshot(frozen['package'], frozen['configuration'])
        return _execute(core, identifier, frozen, runtime)
    except RecoveryPending:
        return core.workflow(identifier)['state']
    except Exception as error:
        with core.repository.connect() as connection:
            row = connection.execute('SELECT state,snapshot_json FROM workflow_runs WHERE id=?', (identifier,)).fetchone()
        if row['state'] in ('completed', 'failed', 'canceled'):
            return row['state']
        current=json.loads(row['snapshot_json'])
        if current.get('pipeline_visit')!=frozen.get('pipeline_visit'):return row['state']
        if current.get('pipeline_submission') and not current.get('pipeline_applied_result'):
            from runteams_core.pipelines.source_pipeline_flow import defer_settlement
            return defer_settlement(core,identifier,current['pipeline_visit'],error)
        admitted = current.get('send_admitted')
        reason = str(error)
        from runteams_core.authoring.creator_contracts import CreatorContractError
        if not admitted and isinstance(error, CreatorContractError):
            reason += f' ({error.code})'
        return finish(core, identifier, 'interrupted' if admitted else 'blocked', reason,visit=frozen.get('pipeline_visit'))
    finally:
        control.end_execution(core, identifier, token)


def _execute(core, identifier, frozen, runtime=None):
    """One admitted send through the original handler; no model retry engine."""
    from runteams_core.employees.source_employee_runtime import validate, create_chat
    validate(frozen['package'])
    executor = getattr(core, 'chat_executor', None)
    if not callable(executor):
        raise ContractError('原员工工作宿主尚未就绪。')
    if frozen.get('rerun'):
        from runteams_core.automation.automation_rerun import assert_knowledge
        try:
            assert_knowledge(frozen)
        except ContractError as error:
            return finish(core, identifier, 'blocked', str(error), visit=frozen.get('pipeline_visit'))
    if frozen.get('pipeline_work') and frozen.get('pipeline_result_correction'):
        from runteams_core.pipelines.source_pipeline_flow import correct_rejected_result
        return correct_rejected_result(core,identifier,executor)
    with core.repository.connect() as c:
        row = c.execute('SELECT wr.*,t.payload_json,t.title FROM workflow_runs wr '
            'JOIN tasks t ON t.id=wr.task_id WHERE wr.id=?', (identifier,)).fetchone()
        frozen = json.loads(row['snapshot_json'])
        # The admission is committed BEFORE sending. Any pre-existing admission
        # represents an unknown/started effect and must not trigger another send.
        if row['state']!='running':return row['state']
        if frozen.get('send_admitted'):
            return finish(core, identifier, 'interrupted',
                '原工作结果需要核对，请查看工作记录。' if frozen.get('pipeline_work') else '原工作结果需要核对，请查看工作对话。',visit=frozen.get('pipeline_visit'))
        if frozen.get('pipeline_work') and 'configuration' not in frozen:
            from runteams_core.configuration.employee_configuration import validate_snapshot
            from runteams_core.pipelines.source_pipeline_control import member_configuration_snapshot
            configuration = member_configuration_snapshot(frozen['package'], frozen['pipeline_work'])
            if configuration is not None:
                if frozen.get('work_chat_id'):
                    raise ContractError('原工作对话缺少已冻结的岗位配置，请核对原工作。')
                validate_snapshot(frozen['package'], configuration)
                frozen['configuration'] = configuration
        from runteams_core.agents.language_policy import snapshot as language_snapshot
        frozen['language_policy'] = language_snapshot(frozen.get('language_policy') or {'communication_language': 'zh-CN'})
        payload = json.loads(row['payload_json'])
        work_context={'employee_work':{'workflow_id':identifier,'task_id':row['task_id']},
            'pipeline_work':frozen['pipeline_work'],'pipeline_generation':frozen['pipeline_generation'],'language_policy':frozen['language_policy']} if frozen.get('pipeline_work') else None
        chat_id = frozen.get('work_chat_id') or create_chat(frozen['package'], title=row['title'],preferred_skill=payload.get('skill_key'),
            configuration_snapshot=frozen.get('configuration'),**({'work_context':work_context} if work_context else {}))
        frozen['work_chat_id'] = chat_id
        c.execute('UPDATE workflow_runs SET snapshot_json=? WHERE id=?', (json.dumps(frozen), identifier))
    if frozen.get('work_folder'):
        from runteams_core.conversations.conversation_folders import inherit
        inherit(chat_id, frozen['work_folder'])
    from runteams_core.storage import product_store
    with device_data.connect() as connection:
        session=product_store.get_chat(chat_id,include_messages=False)
        if frozen.get('pipeline_work'):
            employee_work_contracts.verify_prepared_session(frozen,session,identifier,row['task_id'])
        context=session['context'];context['language_policy']=frozen['language_policy'];context['employee_work']={'workflow_id':identifier,'task_id':row['task_id']}
        if frozen.get('pipeline_work'):
            context['pipeline_work'] = frozen['pipeline_work']
            context['pipeline_generation'] = frozen.get('pipeline_generation')
        connection.execute('UPDATE chats SET context_json=? WHERE id=?',(json.dumps(context),chat_id))
    payload = json.loads(row['payload_json'])
    if frozen.get('pipeline_work'):
        from runteams_core.employees.employee_context import current as employee_context
        try:employee_context().prepare_work(core,chat_id,frozen)
        except employee_work_contracts.WorkPreparationRequired as error:
            with core.repository.connect() as connection:
                current=connection.execute('SELECT snapshot_json FROM workflow_runs WHERE id=?',(identifier,)).fetchone()
                waiting=json.loads(current[0])
                if waiting.get('pipeline_visit')!=frozen['pipeline_visit'] or waiting.get('send_admitted'):
                    raise ContractError('原岗位已经变化，请核对当前工作。') from error
                waiting['pipeline_setup_required']={'chat_id':chat_id,'message':str(error)[:1000]}
                if error.reason:
                    waiting['pipeline_setup_required']['reason']=error.reason
                connection.execute('UPDATE workflow_runs SET snapshot_json=? WHERE id=?',(json.dumps(waiting),identifier))
            raise
        frozen.pop('pipeline_setup_required',None)
    from runteams_core.employees.employee_workspaces import workspace
    from runteams_core.work import task_inputs
    from runteams_core.conversations.conversation_folders import runtime as folder_runtime
    work_root = Path(folder_runtime(chat_id, workspace(chat_id)))
    payload['inputs']=task_inputs.materialize(core.root,row['task_id'],payload.get('inputs'),work_root,core.root/'runteams.db')
    grants={}
    if payload.get('asset_bindings') or any('asset_grant_id' in item for item in payload.get('inputs') or []):
        from runteams_core.employees.source_employee_runtime import package_asset
        from runteams_core.authoring.creator_conversation_assets import extension
        slots=[]
        if payload.get('skill_key'):
            selected=next((extension(b).get('work') for b in package_asset(frozen['package'])['skill_bundles'] if b['package_key']==payload['skill_key']),None)
            if selected is None:raise ContractError('所选工作不属于当前员工运行包。')
            slots=selected.get('assets') or []
        if runtime is None:raise ContractError('原工作资料授权器尚未就绪。')
        blocked,records,grants=runtime._mount_assets({'selected_work':{'work':{'assets':slots}}},
            {'task':{'payload':payload}},work_root,lambda *_:None)
        if blocked:return finish(core,identifier,'blocked',str(records.get('output',{}).get('question','工作资料需要核对。')),visit=frozen.get('pipeline_visit'))
        payload['local_assets']=records
    with core.repository.connect() as connection:
        if not connection.in_transaction:
            connection.execute('BEGIN IMMEDIATE')
        current = connection.execute('SELECT state,snapshot_json FROM workflow_runs WHERE id=?', (identifier,)).fetchone()
        if current['state'] != 'running' or json.loads(current['snapshot_json']).get('send_admitted'):
            return current['state']
        if frozen.get('pipeline_work'):
            from runteams_core.pipelines.source_pipeline_flow import add_approval_history, stage_assignment, stage_prompt
            stage = payload['context']['pipeline_stage']
            stage.update(stage_assignment(frozen))
            add_approval_history(connection, identifier, frozen['pipeline_work'], stage)
        frozen['send_admitted']=True
        order={'schema':'runteams.employee-chat-order/v1','employee_reference':frozen['employee_reference'],
               'package':frozen['package'],'payload':payload,'chat_id':chat_id}
        position_key = 'employee'
        if frozen.get('pipeline_work'):
            order['pipeline_work'] = frozen['pipeline_work']
            order['pipeline_generation'] = frozen.get('pipeline_generation')
            order['pipeline_visit'] = frozen['pipeline_visit']
            position_key = frozen['pipeline_work']['position_key']
        followup = frozen.get('employee_followup')
        if followup:
            order['followup'] = followup.copy()
        attempt = connection.execute('SELECT COALESCE(MAX(attempt),0)+1 FROM employee_runs '
                                     'WHERE workflow_run_id=? AND position_key=?', (identifier, position_key)).fetchone()[0]
        frozen['employee_run_id']=connection.execute('INSERT INTO employee_runs(workflow_run_id,position_key,employee_release_id,attempt,state,input_json,output_json,created_at,updated_at) VALUES(?,?,NULL,?,?,?,?,?,?)',
            (identifier,position_key,attempt,'running',json.dumps(order),'{}',utc_now(),utc_now())).lastrowid
        connection.execute('UPDATE workflow_runs SET snapshot_json=? WHERE id=?',(json.dumps(frozen),identifier))
    prompt = payload['objective']
    if frozen.get('pipeline_work'):
        prompt = stage_prompt(payload['context']['pipeline_stage'])
    operation = 'employee-work:' + str(identifier)
    if followup:
        operation += ':followup:' + followup['operation_id']
        if followup['action'] == 'continue_work':
            prompt = ('继续同一份原工单。先核对这个工作对话中已完成的步骤和实际结果，只处理剩余工作；'
                      '已经确认完成的操作不可重做，结果不明的操作先核对。'
                      '\n\n原工单目标：\n' + prompt)
            if followup['response']:
                prompt += '\n\n本次用户补充：\n' + followup['response']
    details = {key: value for key, value in payload.items() if key not in ('schema', 'objective') and value}
    if details:
        prompt += '\n\n工作资料：\n' + json.dumps(details, ensure_ascii=False)
    from runteams_core.pipelines.pipeline_execution_activity import capture
    with capture(core, identifier, frozen):
        result = executor(chat_id, prompt, core._cancel_event(identifier), operation)
        if grants:
            from runteams_core.assets import local_assets
            changed=[name for name,entry in grants.items() if local_assets.diff_fingerprints(entry['before'],local_assets.fingerprint(entry['grant']))]
            if changed:
                result=('blocked','工作资料已变化，请核对：'+'、'.join(changed))
                if frozen.get('pipeline_work'):
                    from runteams_core.pipelines.source_pipeline_flow import invalidate_result
                    invalidate_result(core,identifier,frozen['pipeline_visit'],result[1])
        status, detail = result
        return finish(core, identifier, status, '' if status == 'completed' else detail,
                      summary=detail if status == 'completed' else '', visit=frozen.get('pipeline_visit'))


def finish(core, identifier, status, reason='', *, summary='', visit=None):
    frozen=snapshot(core,identifier)
    if frozen and frozen.get('pipeline_work'):
        from runteams_core.pipelines.source_pipeline_flow import finish_turn
        return finish_turn(core,identifier,status,reason,expected_visit=visit)
    states = {'completed': 'completed', 'failed': 'failed', 'blocked': 'needs_human',
              'cancelled': 'canceled', 'canceled': 'canceled', 'interrupted': 'interrupted'}
    state = states.get(status, 'interrupted')
    with core.repository.definition_lock(), core.repository.connect() as c:
        row = c.execute('SELECT task_id,state,snapshot_json FROM workflow_runs WHERE id=?', (identifier,)).fetchone()
        if row['state'] == 'canceled':
            state = 'canceled'
        frozen=json.loads(row['snapshot_json']);execution_state=state
        if frozen.get('pipeline_work'):
            from runteams_core.pipelines.source_pipeline_control import read, TERMINAL
            if read(core,frozen['pipeline_work']['reference'],c)['status']=='paused' and state not in TERMINAL:
                frozen['pipeline_pause']={'previous_state':state};state='paused'
        now = utc_now()
        c.execute('UPDATE workflow_runs SET state=?,updated_at=? WHERE id=?', (state, now, identifier))
        c.execute('UPDATE tasks SET state=?,updated_at=? WHERE id=?', (state, now, row['task_id']))
        if frozen.get('pipeline_work'):
            c.execute('UPDATE workflow_runs SET snapshot_json=? WHERE id=?',(json.dumps(frozen),identifier))
        if frozen.get('employee_run_id'):
            output={'status':execution_state,'summary':summary if execution_state=='completed' else '',
                    'output':{},'issues':[reason] if reason else [],'artifacts':[]}
            if execution_state == 'completed':
                from runteams_core.work.work_reports import pinned_work_versions

                work_chat_id = frozen.get('work_chat_id')
                output['report_work_chat_id'] = work_chat_id
                output['report_references'] = pinned_work_versions(c, identifier, work_chat_id)
            # Repeated settlement must not replace the report pins of a completed attempt.
            c.execute("UPDATE employee_runs SET state=?,output_json=?,updated_at=? WHERE id=? AND state!='completed'",
                (execution_state,json.dumps(output),now,frozen['employee_run_id']))
        core.repository.event('workflow_run:'+str(identifier), 'workflow.'+state,
            {'reason': reason}, connection=c)
    return state


def _document_reader(core, workflow_ids):
    """Read the selected workflows' artifacts and legacy release ownership once."""
    from runteams_core.employees.employee_binding import related_references
    from runteams_core.employees.employee_references import matching_references

    statement = ('SELECT a.*,r.employee_release_id,r.workflow_run_id AS run_workflow_id '
                 'FROM artifacts a LEFT JOIN employee_runs r ON r.id=a.employee_run_id '
                 'WHERE a.trashed_at IS NULL')
    parameters = ()
    if workflow_ids is not None:
        ids = 'SELECT value FROM json_each(?1)'
        statement += (f" AND (json_extract(a.meta_json,'$.workflow_id') IN ({ids}) "
                      f"OR json_extract(a.meta_json,'$.workflow_run_id') IN ({ids}) "
                      f"OR r.workflow_run_id IN ({ids}))")
        parameters = (json.dumps(workflow_ids),)
    with core.repository.connect() as connection:
        values = connection.execute(statement + ' ORDER BY a.id DESC', parameters).fetchall()
        releases = connection.execute('SELECT id,employee_id,source_ref_json FROM employee_releases').fetchall()

    by_work = {}
    for value in values:
        meta = json.loads(value['meta_json'])
        work = meta.get('workflow_id') or meta.get('workflow_run_id') or value['run_workflow_id']
        group = work if workflow_ids is not None else None
        by_work.setdefault(group, []).append({**dict(value), 'meta_json': meta, 'size': meta.get('size'),
            'purpose': meta.get('purpose'), 'workflow_id': work, 'storage_scope': 'device'})
    release_owners = [(row['id'], row['employee_id'],
                       json.loads(row['source_ref_json']).get('native_asset', {}).get('employee_reference'))
                      for row in releases]

    def read(reference, workflow_id):
        owners = related_references(checked_reference(reference))
        with matching_references(owners) as matches:
            release_ids = set()
            asset_ids = set()
            for release_id, employee_id, native in release_owners:
                if native and matches(native):
                    release_ids.add(release_id)
                    asset_ids.add(employee_id)
            result = []
            seen = set()
            for row in by_work.get(workflow_id, ()):
                meta = row['meta_json']
                owner = meta.get('employee_reference')
                belongs = matches(owner) if owner else (row['employee_release_id'] in release_ids or
                    meta.get('source') == 'employee_run' and meta.get('employee_id') in asset_ids)
                root = meta.get('revision_of') or row['id']
                if belongs and root not in seen:
                    seen.add(root)
                    result.append(row)
            return result
    return read


def documents(core, reference, workflow_id=None):
    reference = checked_reference(reference)
    read = _document_reader(core, None if workflow_id is None else [workflow_id])
    return read(reference, workflow_id)


def detail(core, identifier, *, read_documents=None):
    with core.repository.connect() as connection:
        run=connection.execute('SELECT * FROM workflow_runs WHERE id=?',(identifier,)).fetchone()
        task=connection.execute('SELECT * FROM tasks WHERE id=?',(run['task_id'],)).fetchone()
        attempts=connection.execute('SELECT * FROM employee_runs WHERE workflow_run_id=? ORDER BY id DESC',(identifier,)).fetchall()
    frozen=json.loads(run['snapshot_json'])
    if frozen.get('schema')!=employee_work_contracts.SCHEMA:return core.workflow(identifier)
    if read_documents is None:
        read_documents = _document_reader(core, [identifier])
    artifacts=read_documents(frozen['employee_reference'],identifier)
    owned={canonical_reference(frozen['employee_reference']):artifacts}
    if frozen.get('pipeline_work'):
        for attempt in attempts:
            reference=json.loads(attempt['input_json'])['employee_reference'];key=canonical_reference(reference)
            if key not in owned:owned[key]=read_documents(reference,identifier)
        artifacts=list({item['id']:item for items in owned.values() for item in items}.values())
    decoded=[]
    for attempt in attempts:
        item=dict(attempt);item['input_json']=json.loads(item['input_json']);item['output_json']=json.loads(item['output_json'])
        reference=item['input_json'].get('employee_reference',frozen['employee_reference']) if frozen.get('pipeline_work') else frozen['employee_reference']
        if frozen.get('pipeline_work'):
            versions=[frozen]+[h['snapshot'] for h in frozen.get('pipeline_history',[])]
            original=next((v for v in versions if v['pipeline_visit']==item['input_json']['pipeline_visit']
                and v['employee_reference']==reference),None)
            if original is None:raise ContractError('岗位尝试缺少原员工版本记录。')
            item['employee_name']=original['employee']['name']
        item['artifacts']=owned.get(canonical_reference(reference),artifacts);item['work']={'employee_reference':reference,'objective':item['input_json']['payload']['objective']}
        if not frozen.get('pipeline_work') and item['state']=='running' and item['id']==frozen.get('employee_run_id'):
            from runteams_core.pipelines.pipeline_execution_activity import read as read_activity
            activity=read_activity(core,identifier,item['id'],frozen.get('work_chat_id'))
            if activity:item['live_activity']=activity
        decoded.append(item)
    return {**dict(run),'snapshot_json':frozen,'task':{**dict(task),'payload_json':json.loads(task['payload_json'])},
        'employee_runs':decoded,'artifacts':artifacts,'team_parameters':{},'events':core.repository.events('workflow_run:'+str(identifier)),'storage_scope':'device'}


def canonical_reference(reference):
    return json.dumps(reference,sort_keys=True,separators=(',',':'))


def delivery(core, job, reports, *, read_documents=None):
    from runteams_core.work.result_views import delivery_view, output_fields
    from runteams_core.work.work_reports import apply_to_delivery
    work=detail(core,job['id'],read_documents=read_documents);attempts=[]
    for run in work['employee_runs']:
        output=run['output_json'];attempts.append({**run,'employee_name':run.get('employee_name',work['snapshot_json']['employee']['name']),
            'summary':output.get('summary',''),'issues':output.get('issues',[]),
            'output':output.get('output') or {}, 'work_done':output.get('work_done') or [],
            'fields':output_fields(output['output'],{}) if output.get('output') else [],'actions':[]})
    result=apply_to_delivery(core,delivery_view({**job,'created_at':work['created_at'],'updated_at':work['updated_at'],'attempts':attempts},[]),reports)
    pipeline=work['snapshot_json'].get('pipeline_work')
    if pipeline:
        # The record and both task entry points resolve the same authorized ledger row.
        result['pipeline_reference']=pipeline['reference']
        if result['state']=='completed':
            from runteams_core.pipelines import pipeline_task_report
            result['delivery_document'] = pipeline_task_report.final_delivery_reference(core, work)
    else:
        result['task_kind']='employee'
    return result


def results(core,reference,workflow_id=None):
    with core.repository.read_snapshot():
        return _results(core, reference, workflow_id)


def _results(core, reference, workflow_id):
    from runteams_core.work.work_reports import catalog as report_catalog, standalone_results

    jobs = catalog(reference, core=core, limit=500)
    if workflow_id is not None:
        jobs = [job for job in jobs if job['id'] == workflow_id]
    sdk_ids = [job['id'] for job in jobs if snapshot(core, job['id']) is not None]
    read_documents = _document_reader(core, sdk_ids) if sdk_ids else None
    sdk_ids = set(sdk_ids)
    reports = report_catalog(core)
    report_groups = {}
    for report in reports:
        report_groups.setdefault(report['binding'].get('workflow_id'), []).append(report)
    deliveries = []
    for job in jobs:
        if job['id'] in sdk_ids:
            deliveries.append(delivery(core, job, report_groups.get(job['id'], []), read_documents=read_documents))
        else:
            deliveries.extend(core.contextual_results(workflow_id=job['id'])['results'])
    deliveries.extend(standalone_results(reports,reference))
    deliveries.sort(key=lambda item:item['updated_at'],reverse=True)
    return {'schema':'runteams.result-view/v1','scope':{'employee_reference':checked_reference(reference)},'results':deliveries}
