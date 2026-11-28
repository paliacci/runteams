"""Pure exact employee-pin declarations and compiler selection metadata.

These facts neither acquire assets nor authorize their use or redistribution.
"""
import copy
from pathlib import Path
from runteams_core.authoring.creator_contracts import CreatorContractError, digest, relative


def schema():
    key = {'type': 'string', 'pattern': '^[a-z][a-z0-9-]{0,79}$'}
    sha = {'type': 'string', 'pattern': '^[a-f0-9]{64}$'}
    path = {'type': 'string', 'minLength': 1, 'maxLength': 240}
    common = {'employee_source': path, 'skills': {'type': 'array', 'items': key,
               'minItems': 1, 'maxItems': 64, 'uniqueItems': True}}
    uuid = {'type': 'string', 'pattern': '^[a-f0-9]{8}(-[a-f0-9]{4}){3}-[a-f0-9]{12}$'}
    return {'oneOf': [
        {'type': 'object', 'additionalProperties': False,
         'required': ['kind', 'source_id', 'employee_source', 'revision', 'skills'],
         'properties': {**common, 'kind': {'const': 'source'}, 'source_id': sha,
                        'revision': {'type': 'string', 'pattern': '^(r-)?[a-f0-9]{64}$'}}},
        {'type': 'object', 'additionalProperties': False,
         'required': ['kind', 'installation_id', 'release_id', 'employee_source', 'sha256', 'skills'],
         'properties': {**common, 'kind': {'const': 'download'}, 'installation_id': uuid,
                        'release_id': uuid, 'sha256': sha, 'rental_source_id': sha}}]}


def checked(pin):
    from jsonschema import Draft202012Validator
    if next(Draft202012Validator(schema()).iter_errors(pin), None):
        raise CreatorContractError('invalid_employee_dependency')
    relative(pin['employee_source'])
    return copy.deepcopy(pin)


def selector(member):
    return member.get('source') or member['ref']


def key(member):
    return digest(member['dependency']) if 'dependency' in member else member['source']


def skills(member, employees):
    if 'dependency' in member:
        return checked(member['dependency'])['skills']
    return [Path(path).name for path in employees[relative(member['source'])]['skill_dirs']]


def requires_handoff(graph, position, work):
    key = position['key']
    required = set(work.get('input_schema', {}).get('required', []))
    return work.get('requires_upstream') or any(
        field.get('source') == 'employee' and field.get('display', 'handoff') == 'handoff'
        and key in field.get('visible_to', []) and key not in field.get('writers', [])
        and (field.get('required') or field['key'] in required)
        for field in graph.get('parameters', []))


def _possible_targets(edges, position, work_for):
    from runteams_core.foundation.contracts import PIPELINE_FLOW_ORDER, PIPELINE_OUTCOME_PREFIX, match_route
    if position['kind'] == 'approval':
        return {edge['to'] for edge in edges}
    routes = {edge['when'][len(PIPELINE_OUTCOME_PREFIX):] for edge in edges
              if edge.get('when', '').startswith(PIPELINE_OUTCOME_PREFIX)}
    if routes:
        schema = work_for(position).get('output_schema') or {}
        field = schema.get('properties', {}).get('route', {})
        choices = ([field['const']] if 'const' in field else field.get('enum')) if isinstance(field, dict) else None
        if choices is not None:
            routes = {value for value in choices if isinstance(value, str)}
        if choices is None or 'route' not in schema.get('required', []):
            routes.add('')
    else:
        routes = {''}
    results = [('completed', route) for route in routes]
    results.extend((status, '') for status in ('failed', 'blocked', 'needs_human'))
    return {edge['to'] for status, route in results
            if (edge := match_route(edges, PIPELINE_FLOW_ORDER, status, route))}


def upstream_issues(graph, work_for):
    from runteams_core.foundation.contracts import PIPELINE_FLOW_ORDER, effective_edges, flow_position_keys
    positions = graph['positions']
    by_key = {p['key']: p for p in positions}
    keys = by_key.keys()
    edges = effective_edges(graph)
    if graph.get('routing_policy') == PIPELINE_FLOW_ORDER and positions:
        outgoing = {}
        for edge in edges:
            outgoing.setdefault(edge['from'], []).append(edge)
        start = flow_position_keys(graph)[0]
        reached, pending = {start}, [start]
        while pending:
            current = pending.pop()
            for target in _possible_targets(outgoing.get(current, []), by_key[current], work_for):
                if target in keys and target not in reached:
                    reached.add(target)
                    pending.append(target)
        connected = reached - {start}
    else:
        connected = {e['to'] for e in edges if e['from'] in keys and e['from'] != e['to']}
    return {p['key']: p['name'] for p in positions if p['kind'] == 'employee'
            and p['key'] not in connected and requires_handoff(graph, p, work_for(p))}


def require_upstream(issues):
    if issues:
        from runteams_core.foundation.contracts import ContractError
        raise ContractError('请先给这些岗位连接上游：' + '、'.join(issues.values()) +
                            '。在上游岗位的「工作下游」中选择对应岗位。')
