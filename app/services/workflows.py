import json
from sqlalchemy import select
from ..extensions import db
from ..models import Lot, LotMovement, Operation, RouteStep, Nonconformance, ReworkTransaction, InspectionResult, ModuleSerial, GenealogyLink
from .audit import record


class WorkflowError(ValueError): pass


def move_lot(lot_id, destination_step, quantity, reason, actor):
    lot = db.session.execute(select(Lot).where(Lot.id == lot_id).with_for_update()).scalar_one()
    route = lot.job_order.route
    steps = sorted(route.steps, key=lambda s: s.sequence)
    if destination_step != lot.current_step + 1 or destination_step >= len(steps):
        raise WorkflowError("Lot can move only to the next configured route step.")
    current_process = steps[lot.current_step].process_id
    completed = db.session.scalar(select(Operation.id).where(Operation.lot_id == lot_id, Operation.process_id == current_process, Operation.status == "Completed"))
    if not completed:
        raise WorkflowError("Complete the current route operation before moving the lot.")
    if quantity <= 0 or quantity > lot.quantity:
        raise WorkflowError("Movement quantity must be positive and cannot exceed lot quantity.")
    if not reason or not reason.strip():
        raise WorkflowError("Movement reason is required.")
    old = lot.current_step
    lot.current_step = destination_step
    lot.status = "In Progress"
    db.session.add(LotMovement(lot_id=lot.id, from_step=old, to_step=destination_step,
                               quantity=quantity, reason=reason, operator_id=actor.id))
    record("MOVE", "Lot", lot.id, {"from_step": old, "to_step": destination_step, "quantity": quantity}, lot.factory_id, actor.id)


def complete_operation(lot_id, input_qty, good_qty, rejected_qty, rework_qty, actor, equipment_id=None, parameters=None, remarks=None):
    lot = db.session.execute(select(Lot).where(Lot.id == lot_id).with_for_update()).scalar_one()
    steps = sorted(lot.job_order.route.steps, key=lambda s: s.sequence)
    if lot.current_step >= len(steps):
        raise WorkflowError("This lot has completed its configured route.")
    if input_qty <= 0 or good_qty < 0 or rejected_qty < 0 or rework_qty < 0 or input_qty != good_qty + rejected_qty + rework_qty:
        raise WorkflowError("Input quantity must equal good + rejected + rework, with non-negative output quantities.")
    if input_qty > lot.quantity:
        raise WorkflowError("Input quantity exceeds the available lot quantity.")
    process_id = steps[lot.current_step].process_id
    existing = db.session.scalar(select(Operation.id).where(Operation.lot_id == lot_id, Operation.process_id == process_id, Operation.status == "Completed"))
    if existing:
        raise WorkflowError("This process operation is already completed. Use a controlled correction transaction.")
    op = Operation(lot_id=lot.id, process_id=process_id, equipment_id=equipment_id, operator_id=actor.id,
                   input_qty=input_qty, good_qty=good_qty, rejected_qty=rejected_qty, rework_qty=rework_qty,
                   parameters=json.dumps(parameters or {}), remarks=remarks, status="Completed")
    db.session.add(op)
    db.session.flush()
    lot.quantity = good_qty + rework_qty
    if lot.quantity == 0: lot.status = "Rejected"
    elif rejected_qty: lot.status = "Hold"
    elif rework_qty: lot.status = "Rework"
    elif lot.current_step == len(steps) - 1:
        lot.status = "Completed"
        for index in range(good_qty):
            serial=ModuleSerial(serial_number=f"{lot.number}-{index+1:04d}",lot_id=lot.id,job_order_id=lot.job_order_id,status="Finished")
            db.session.add(serial); db.session.flush()
            db.session.add(GenealogyLink(serial_id=serial.id,entity_type="LOT",entity_id=lot.id,detail=lot.number))
            db.session.add(GenealogyLink(serial_id=serial.id,entity_type="JOB_ORDER",entity_id=lot.job_order_id,detail=lot.job_order.number))
    else:
        lot.current_step += 1
        lot.status="In Progress"
    record("COMPLETE", "Operation", op.id, {"lot": lot.number, "process_id": process_id,
           "input": input_qty, "good": good_qty, "rejected": rejected_qty, "rework": rework_qty}, lot.factory_id, actor.id)
    return op


def record_inspection(lot_id, result, details, actor, template_id=None, remarks=None):
    if result not in {"Pass", "Fail", "Hold", "Rework"}:
        raise WorkflowError("Inspection result must be Pass, Fail, Hold or Rework.")
    lot = db.session.get(Lot, lot_id)
    row = InspectionResult(lot_id=lot_id, template_id=template_id, inspector_id=actor.id,
                           result=result, details=json.dumps(details), remarks=remarks)
    db.session.add(row)
    if result in {"Fail", "Hold", "Rework"}:
        lot.status = result
    elif lot.status in {"Hold", "Rework"}:
        lot.status = "In Progress"
    db.session.flush()
    record("INSPECT", "InspectionResult", row.id, {"result": result}, lot.factory_id, actor.id)
    return row


def create_rework(lot_id, nonconformance_id, quantity, action, reason, actor):
    lot = db.session.get(Lot, lot_id)
    if quantity <= 0 or quantity > lot.quantity:
        raise WorkflowError("Rework quantity must be positive and cannot exceed available lot quantity.")
    row = ReworkTransaction(lot_id=lot_id, nonconformance_id=nonconformance_id,
                            quantity=quantity, action=action, reason=reason)
    db.session.add(row)
    lot.status = "Rework"
    db.session.flush()
    record("REWORK", "ReworkTransaction", row.id, {"quantity": quantity, "action": action}, lot.factory_id, actor.id)
    return row
