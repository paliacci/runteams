"""Original SDK work dispatch/projections shared by account and library hosts."""
import json
from runteams_core.foundation.contracts import ContractError

class SourceWorkService:
    def document_page_ids(self, payload, identifier=None):
        artifacts = {identifier} if identifier else set()
        workflows = set()
        for row in [payload, *payload.get('documents', []), *payload.get('revisions', [])]:
            for field in ('id', 'document_root_id'):
                if row.get(field):
                    artifacts.add(row[field])
            if row.get('workflow_id'):
                workflows.add(row['workflow_id'])
        return self.page_ids(workflow_ids=workflows, artifact_ids=artifacts)

    def overview_page_ids(self, results):
        """Include links for the activity and deliveries shown in this overview."""
        workflows, artifacts = set(), set()
        for result in results:
            if result.get('workflow_id'):
                workflows.add(result['workflow_id'])
            documents = (result.get('report_document'), result.get('delivery_document'))
            for document in documents:
                if document:
                    artifacts.add(document['id'])
            for contribution in result.get('contributions') or []:
                for file in contribution.get('artifacts') or []:
                    artifacts.add(file['id'])
                    root = (file.get('meta_json') or {}).get('revision_of')
                    if root:
                        artifacts.add(int(root))
        return self.page_ids(workflow_ids=workflows, artifact_ids=artifacts)

    def page_ids(self, *, workflow_ids=None, artifact_ids=None):
        """Public work identities grant no asset or platform access."""
        all_resources = workflow_ids is None and artifact_ids is None
        selections = []
        for public, table, metadata, identifiers in (
                ('workflows', 'workflow_runs', '', workflow_ids),
                ('artifacts', 'artifacts', ',item.name,item.meta_json', artifact_ids)):
            selected = tuple(sorted(set(identifiers or ())))
            if all_resources or selected:
                selections.append((public, table, metadata, selected))
        if not selections:
            return []
        with self.repository.read_snapshot() as connection:
            items = self._page_ids(connection, selections)
        if items is not None:
            return items
        with self.repository.connect() as connection:
            return self._page_ids(connection, selections, register_missing=True)

    def _page_ids(self, connection, selections, *, register_missing=False):
        items, documents = [], []
        for public, table, metadata, selected in selections:
            where = 'WHERE item.id IN (SELECT value FROM json_each(?)) ' if selected else ''
            selection = (json.dumps(selected),) if selected else ()
            rows = connection.execute(
                f'SELECT item.id,resource.identity{metadata} FROM {table} item '
                'LEFT JOIN device_work_resources resource ON resource.resource=? AND resource.id=item.id '
                f'{where}ORDER BY item.id', (table, *selection)).fetchall()
            for row in rows:
                identifier, identity = row['id'], row['identity']
                if identity is None and not register_missing:
                    return None
                public_id = ('local-' + identity.replace('-', '') if identity is not None else
                    self.repository.storage.public_id(table, identifier))
                item = {'resource': public, 'id': str(identifier), 'public_id': public_id}
                items.append(item)
                if table == 'artifacts':
                    meta = self._decode_meta(row['meta_json'])
                    if self.is_document_artifact(meta, row['name']):
                        document = {**item, 'resource': 'documents'}
                        root = str(meta.get('revision_of') or '')
                        if root.isascii() and root.isdecimal() and root != str(identifier):
                            document['document_root_id'] = root
                        documents.append(document)
        return items + documents


    def execute_claimed_workflow(self, workflow_run_id, runtime, max_attempts=3, retry_delay_sec=5):
        from runteams_core.employees.employee_chat_work import snapshot, execute, finish
        frozen = snapshot(self, workflow_run_id, include_native=True)
        from runteams_core.employees.employee_work_contracts import SCHEMA
        if frozen and frozen.get('schema') == SCHEMA:
            return execute(self, workflow_run_id, frozen, runtime)
        rerun = (frozen or {}).get('rerun')
        if rerun and rerun.get('reference'):
            from runteams_core.automation.automation_rerun import assert_knowledge
            try:
                assert_knowledge(frozen, reference=rerun['reference'])
            except ContractError as error:
                return finish(self, workflow_run_id, 'blocked', str(error))
        return super().execute_claimed_workflow(workflow_run_id,runtime,max_attempts,retry_delay_sec)


    def recover_interrupted_workflow(self, workflow_run_id):
        from runteams_core.employees.employee_chat_work import snapshot, finish
        frozen=snapshot(self,workflow_run_id)
        if frozen is not None:
            if frozen.get('pipeline_work'):
                from runteams_core.pipelines.source_pipeline_flow import recover
                return recover(self,workflow_run_id)
            else:finish(self,workflow_run_id,'interrupted','原工作结果需要核对，不会自动重发。')
            return True
        return super().recover_interrupted_workflow(workflow_run_id)


    def workflow(self,workflow_run_id):
        from runteams_core.employees.employee_chat_work import snapshot, detail
        if snapshot(self,workflow_run_id) is not None:return detail(self,workflow_run_id)
        return super().workflow(workflow_run_id)


    def retry_workflow(self,workflow_run_id):
        from runteams_core.employees.employee_chat_work import snapshot
        frozen = snapshot(self,workflow_run_id)
        if frozen is not None:
            if frozen.get('pipeline_work'):
                from runteams_core.pipelines.source_pipeline_work import retry_before_send
                return retry_before_send(self,workflow_run_id)
            raise ContractError('请在原员工工作对话中核对结果后继续，不会重复发送原任务。')
        return super().retry_workflow(workflow_run_id)


    def respond_to_human(self,workflow_run_id,response,choice=None):
        from runteams_core.employees.employee_chat_work import snapshot
        if snapshot(self,workflow_run_id) is not None:
            raise ContractError('请在原员工工作对话中回答问题。')
        return super().respond_to_human(workflow_run_id,response,choice)


    def _document_employee_owner(self):
        from runteams_core.documents.document_ownership import current_document_owner
        return current_document_owner()


    def _document_owner_names(self,connection,owner_ids):
        # Frozen work identity is display metadata, never a current asset grant.
        if not owner_ids:return {}
        placeholders=','.join('?' for _ in owner_ids)
        names={}
        for row in connection.execute('SELECT employee_id,snapshot_json FROM employee_releases '
                f'WHERE employee_id IN ({placeholders}) ORDER BY id DESC',list(owner_ids)):
            names.setdefault(int(row['employee_id']),json.loads(row['snapshot_json'])['employee']['name'])
        return names


    def _document_position_employee(self,position):
        frozen=position.get('employee') or {}
        return frozen.get('employee') if isinstance(frozen.get('employee'),dict) else frozen


    def _revision_was_handed_off(self,connection,artifact):
        # Inputs store portable device refs; rows expose resolved file paths.
        # Compare the same identity so an already consumed human revision is
        # never overwritten or unlinked by the next autosave.
        if not artifact['employee_run_id']:return False
        refs={str(artifact['ref']),self.repository.storage.canonical_data(artifact['ref'])}
        for row in connection.execute('SELECT input_json FROM employee_runs WHERE workflow_run_id=('
                'SELECT workflow_run_id FROM employee_runs WHERE id=?)',(int(artifact['employee_run_id']),)):
            values=[json.loads(row['input_json'] or '{}')]
            while values:
                value=values.pop()
                if isinstance(value,dict):values.extend(value.values())
                elif isinstance(value,list):values.extend(value)
                elif isinstance(value,str) and any(ref in value for ref in refs):return True
        return False


    def recover_source_workflows(self):
        from runteams_core.employees.employee_chat_work import finish
        from runteams_core.employees.employee_work_contracts import SCHEMA
        with self.repository.connect() as connection:
            ids=[row['id'] for row in connection.execute(
                "SELECT w.id FROM workflow_runs w JOIN tasks t ON t.id=w.task_id "
                "WHERE t.trashed_at IS NULL AND (w.state='running' OR json_extract(w.snapshot_json,'$.pipeline_execution.active')=1 "
                "OR json_extract(w.snapshot_json,'$.pipeline_recovery_pending')=1) "
                "AND json_extract(w.snapshot_json,'$.schema')=? AND (json_type(w.snapshot_json,'$.pipeline_work') IS NULL "
                "OR NOT EXISTS(SELECT 1 FROM device_work_restore_barriers b WHERE b.workflow_run_id=w.id))", (SCHEMA,))]
        from runteams_core.pipelines.source_pipeline_flow import RecoveryPending
        for identifier in ids:
            try:self.recover_interrupted_workflow(identifier)
            except RecoveryPending:self.__dict__.setdefault('_pending_pipeline_recoveries',set()).add(identifier)
            except (ContractError,RuntimeError) as error:
                from runteams_core.employees.employee_chat_work import snapshot
                current=snapshot(self,identifier)
                if not current or not current.get('pipeline_submission'):raise
                from runteams_core.pipelines.source_pipeline_flow import defer_settlement
                defer_settlement(self,identifier,current['pipeline_visit'],error)
        return ids


    def claim_workflow(self,workflow_run_id=None):
        # Only known pending pipeline settlements use this retry. An ordinary
        # employee queue has no extra scan, program call, or model retry.
        self._actor()
        pending=self.__dict__.get('_pending_pipeline_recoveries',set())
        if pending:
            import time
            from runteams_core.pipelines.source_pipeline_flow import recover, RecoveryPending
            if time.monotonic()>=getattr(self,'_next_pipeline_recovery_at',0):
                self._next_pipeline_recovery_at=time.monotonic()+5
                ordered=sorted(pending)
                if not ordered:return super().claim_workflow(workflow_run_id)
                offset=getattr(self,'_pipeline_recovery_cursor',0)%len(ordered)
                self._pipeline_recovery_cursor=offset+1
                for identifier in ordered[offset:offset+1]:
                    with self.repository.connect() as connection:
                        row=connection.execute('SELECT snapshot_json FROM workflow_runs WHERE id=?',(identifier,)).fetchone()
                    frozen=json.loads(row[0]) if row else {}
                    if not frozen.get('pipeline_recovery_pending'):pending.discard(identifier);continue
                    if (frozen.get('pipeline_execution') or {}).get('active'):continue
                    try:recover(self,identifier)
                    except (ContractError,RuntimeError):continue
        return super().claim_workflow(workflow_run_id)

