"""Shared workflow start selection and execution visit limit."""
from runteams_core.foundation.contracts import ContractError, PIPELINE_FLOW_ORDER, flow_position_keys

MAX_VISITS = 50


def start_position(definition):
    if definition.get('routing_policy') == PIPELINE_FLOW_ORDER:
        order = flow_position_keys(definition)
        if not order:
            raise ContractError('请先给智能体团队添加岗位。')
        return order[0]
    position_keys = {item["key"] for item in definition.get("positions") or []}
    targets = {edge["to"] for edge in definition.get("edges") or []
               if edge.get("to") in position_keys}
    starts = [item["key"] for item in definition.get("positions") or []
              if item["key"] not in targets]
    if not starts and definition.get("positions"):
        starts = [definition["positions"][0]["key"]]
    if len(starts) != 1:
        raise ContractError("智能体团队必须有且只有一个起点")
    return starts[0]
