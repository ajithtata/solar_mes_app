import json
from datetime import datetime
from flask import Blueprint, render_template, request, redirect, url_for, flash, abort
from flask_login import current_user
from sqlalchemy import select
from ..extensions import db
from ..models import JobOrder, JobOrderCellBatch, Lot, Factory, Item, ManufacturingRoute, ProductionLine, Equipment, Operation, InspectionResult, Nonconformance, ReworkTransaction, MaterialConsumption, CellIdentity, ModuleSerial
from ..security.access import permission_required, can_access_factory
from ..services.audit import record
from ..services.workflows import WorkflowError, move_lot, complete_operation

bp=Blueprint("production",__name__,url_prefix="/production")

_LOT_ALPHABET="0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZ"

def next_lot_number():
    """Return the next unique, seven-character base-36 lot number."""
    maximum=0
    for value in db.session.scalars(select(Lot.number)).all():
        if len(value)==7 and all(char in _LOT_ALPHABET for char in value.upper()):
            maximum=max(maximum,int(value.upper(),36))
    value=maximum+1
    while value < 36**7:
        encoded=""
        remaining=value
        while remaining:
            remaining,digit=divmod(remaining,36)
            encoded=_LOT_ALPHABET[digit]+encoded
        candidate=encoded.rjust(7,"0")
        if not Lot.query.filter_by(number=candidate).first():
            return candidate
        value+=1
    raise ValueError("The seven-character lot number range is exhausted.")

@bp.route("/jobs",methods=["GET","POST"])
@permission_required("production.manage")
def jobs():
    editing=db.session.get(JobOrder,request.args.get("edit") or request.form.get("edit_id")) if (request.args.get("edit") or request.form.get("edit_id")) else None
    tab=request.args.get("tab") or ("edit" if editing else "create")
    if request.method=="POST":
        try: qty=int(request.form["planned_quantity"])
        except ValueError: qty=0
        factory_id=request.form.get("factory_id"); number=request.form.get("number","").strip()
        if not can_access_factory(factory_id): abort(403)
        route=db.session.get(ManufacturingRoute,request.form.get("route_id"))
        product_id=request.form.get("product_id")
        line=db.session.get(ProductionLine,request.form.get("line_id")) if request.form.get("line_id") else None
        if qty<1 or not route or not route.approved or route.factory_id!=factory_id or route.product_id!=product_id or (line and line.factory_id!=factory_id): flash("Select an approved route for this product and factory, a matching line, and a positive planned quantity.","danger")
        elif JobOrder.query.filter(JobOrder.number==number,JobOrder.id!= (editing.id if editing else "")).first(): flash("Job order number already exists.","danger")
        else:
            def optional_float(key):
                value=request.form.get(key,"").strip()
                return float(value) if value else None
            cell_batches=[]
            batch_numbers=request.form.getlist("cell_batch_number[]")
            try:
                for i,batch_number in enumerate(batch_numbers):
                    if not batch_number.strip():
                        continue
                    def cell_value(field):
                        values=request.form.getlist(field+"[]")
                        return values[i].strip() if i<len(values) else ""
                    cell_batches.append({"batch_number":batch_number.strip(),"part_number":cell_value("cell_part_number") or None,"quantity":int(cell_value("cell_quantity")) if cell_value("cell_quantity") else None,"wattage":float(cell_value("cell_wattage")) if cell_value("cell_wattage") else None,"efficiency":float(cell_value("cell_efficiency")) if cell_value("cell_efficiency") else None,"technology":cell_value("cell_technology") or None,"country":cell_value("cell_country") or None,"grade":cell_value("cell_grade") or None,"description":cell_value("cell_description") or None})
            except ValueError:
                flash("Cell quantity, wattage, and efficiency must be numeric.","danger"); return redirect(url_for("production.jobs",edit=editing.id) if editing else url_for("production.jobs"))
            if editing:
                if not can_access_factory(editing.factory_id): abort(403)
                if editing.lots and (editing.factory_id!=factory_id or editing.product_id!=product_id or editing.route_id!=route.id): flash("Factory, product, and route cannot change after lots are created.","danger"); return redirect(url_for("production.jobs",edit=editing.id))
                if sum(l.quantity for l in editing.lots)>qty: flash("Planned quantity cannot be less than the quantities already assigned to lots.","danger"); return redirect(url_for("production.jobs",edit=editing.id))
                job=editing; job.factory_id=factory_id; job.product_id=request.form["product_id"]; job.route_id=route.id; job.line_id=request.form.get("line_id") or None; job.number=number; job.planned_quantity=qty
            else:
                job=JobOrder(factory_id=factory_id,product_id=request.form["product_id"],route_id=route.id,line_id=request.form.get("line_id") or None,number=number,planned_quantity=qty); db.session.add(job)
            try:
                job.planned_start=__import__("datetime").datetime.fromisoformat(request.form["planned_start"]) if request.form.get("planned_start") else None
                job.planned_end=__import__("datetime").datetime.fromisoformat(request.form["planned_end"]) if request.form.get("planned_end") else None
                job.module_wattage=optional_float("module_wattage")
            except ValueError:
                db.session.rollback(); flash("Enter valid dates and numeric module wattage.","danger"); return redirect(url_for("production.jobs",edit=editing.id) if editing else url_for("production.jobs"))
            job.module_type=request.form.get("module_type") or None; job.module_country=request.form.get("module_country") or None; job.module_bus_bar=request.form.get("module_bus_bar") or None; job.module_description=request.form.get("module_description") or None
            job.order_type=request.form.get("order_type", "").strip() or None
            job.item=request.form.get("item", "").strip() or None
            job.product_spec=request.form.get("product_spec", "").strip() or None
            job.priority=request.form.get("priority", "").strip() or None
            job.status=request.form.get("status", "Released").strip() or "Released"
            if editing: job.cell_batches.clear()
            for batch in cell_batches: job.cell_batches.append(JobOrderCellBatch(**batch))
            if job.status.casefold()=="released" and not job.lots:
                lot=Lot(factory_id=job.factory_id,job_order_id=job.id,number=next_lot_number(),item=job.item,quantity=job.planned_quantity,planned_completion=job.planned_end,status="Released")
                db.session.add(lot)
                record("CREATE","Lot",lot.id,{"number":lot.number,"quantity":lot.quantity,"job_order":job.number},factory_id)
            record("UPDATE" if editing else "CREATE","JobOrder",job.id,{"number":number},factory_id); db.session.commit(); flash("Job order saved.","success"); return redirect(url_for("production.jobs"))
    jobs_query=JobOrder.query.filter_by(active=True).order_by(JobOrder.created_at.desc()); routes_query=ManufacturingRoute.query.filter_by(active=True,approved=True); lines_query=ProductionLine.query.filter_by(active=True); factories_query=Factory.query.filter_by(active=True)
    if not current_user.has_permission("*"):
        factory_ids=[f.id for f in current_user.factories]; jobs_query=jobs_query.filter(JobOrder.factory_id.in_(factory_ids)); routes_query=routes_query.filter(ManufacturingRoute.factory_id.in_(factory_ids)); lines_query=lines_query.filter(ProductionLine.factory_id.in_(factory_ids)); factories_query=factories_query.filter(Factory.id.in_(factory_ids))
    return render_template("production/jobs.html",jobs=jobs_query.all(),factories=factories_query.all(),products=Item.query.filter_by(active=True,item_type="FG").all(),routes=routes_query.all(),lines=lines_query.all(),editing=editing,tab=tab)

@bp.post("/jobs/<job_id>/delete")
@permission_required("production.manage")
def delete_job(job_id):
    job=db.get_or_404(JobOrder,job_id)
    if not can_access_factory(job.factory_id): abort(403)
    if job.lots or Operation.query.join(Lot).filter(Lot.job_order_id==job.id).first(): flash("Job orders with lots or production history cannot be deleted.","danger")
    else:
        record("DELETE","JobOrder",job.id,{"number":job.number},job.factory_id); db.session.delete(job); db.session.commit(); flash("Job order permanently deleted.","success")
    return redirect(url_for("production.jobs"))

@bp.post("/jobs/<job_id>/lots")
@permission_required("production.manage")
def create_lot(job_id):
    job=db.get_or_404(JobOrder,job_id)
    if not can_access_factory(job.factory_id): abort(403)
    number=next_lot_number()
    try: quantity=int(request.form.get("quantity",0))
    except ValueError: quantity=0
    already=sum(l.quantity for l in job.lots)
    if quantity<1 or already+quantity>job.planned_quantity: flash("Lot quantity must be positive and total lots cannot exceed the job quantity.","danger")
    else:
        completion=request.form.get("planned_completion", "").strip()
        try:
            planned_completion=datetime.fromisoformat(completion) if completion else None
        except ValueError:
            flash("Enter a valid planned completion date.","danger"); return redirect(url_for("production.jobs"))
        lot=Lot(factory_id=job.factory_id,job_order_id=job.id,number=number,item=request.form.get("item", "").strip() or job.item,quantity=quantity,planned_completion=planned_completion,status=request.form.get("status", "Released").strip() or "Released"); db.session.add(lot); record("CREATE","Lot",lot.id,{"number":number,"quantity":quantity},job.factory_id); db.session.commit(); flash(f"Lot {number} created.","success")
    return redirect(url_for("production.lots",tab="view"))

@bp.post("/lots/<lot_id>/edit")
@permission_required("production.manage")
def edit_lot(lot_id):
    lot=db.get_or_404(Lot,lot_id)
    if not can_access_factory(lot.factory_id): abort(403)
    try: quantity=int(request.form.get("quantity",0))
    except ValueError: quantity=0
    number=request.form.get("number","").strip()
    other=Lot.query.filter(Lot.number==number,Lot.id!=lot.id).first()
    used=bool(Operation.query.filter_by(lot_id=lot.id).first() or lot.operations or lot.current_step>0 or InspectionResult.query.filter_by(lot_id=lot.id).first() or Nonconformance.query.filter_by(lot_id=lot.id).first() or ReworkTransaction.query.filter_by(lot_id=lot.id).first() or MaterialConsumption.query.filter_by(lot_id=lot.id).first() or CellIdentity.query.filter_by(lot_id=lot.id).first() or ModuleSerial.query.filter_by(lot_id=lot.id).first())
    if used and (number!=lot.number or quantity!=lot.quantity): flash("Lot number and quantity cannot change after production history is recorded.","danger")
    elif quantity<1 or sum(l.quantity for l in lot.job_order.lots if l.id!=lot.id)+quantity>lot.job_order.planned_quantity: flash("Lot quantity must be positive and fit within the job order quantity.","danger")
    elif other: flash("Lot number already exists.","danger")
    else:
        lot.number=number; lot.quantity=quantity
        if "item" in request.form: lot.item=request.form.get("item", "").strip() or None
        if "planned_completion" in request.form:
            completion=request.form.get("planned_completion", "").strip()
            try: lot.planned_completion=datetime.fromisoformat(completion) if completion else None
            except ValueError:
                flash("Enter a valid planned completion date.","danger"); return redirect(url_for("production.lots",tab="edit",edit=lot.id))
        if "status" in request.form: lot.status=request.form.get("status", "").strip() or lot.status
        record("UPDATE","Lot",lot.id,{"number":number,"quantity":quantity},lot.factory_id); db.session.commit(); flash("Lot updated.","success")
    return redirect(url_for("production.lots",tab="edit",edit=lot.id))

@bp.post("/lots/<lot_id>/delete")
@permission_required("production.manage")
def delete_lot(lot_id):
    lot=db.get_or_404(Lot,lot_id)
    if not can_access_factory(lot.factory_id): abort(403)
    has_history=bool(lot.operations or lot.current_step>0 or lot.status not in {"Released","Hold"} or InspectionResult.query.filter_by(lot_id=lot.id).first() or Nonconformance.query.filter_by(lot_id=lot.id).first() or ReworkTransaction.query.filter_by(lot_id=lot.id).first() or MaterialConsumption.query.filter_by(lot_id=lot.id).first() or CellIdentity.query.filter_by(lot_id=lot.id).first() or ModuleSerial.query.filter_by(lot_id=lot.id).first())
    if has_history: flash("Lots with quality, traceability, or production history cannot be deleted.","danger")
    else:
        job=lot.job_order; db.session.delete(lot); record("DELETE","Lot",lot.id,{"number":lot.number},lot.factory_id); db.session.commit(); flash("Lot deleted.","success")
    return redirect(url_for("production.jobs"))

@bp.get("/lots")
@permission_required("production.view")
def lots():
    stmt=select(Lot).order_by(Lot.created_at.desc())
    if not current_user.has_permission("*"): stmt=stmt.where(Lot.factory_id.in_([f.id for f in current_user.factories]))
    available_jobs=JobOrder.query.filter_by(active=True).order_by(JobOrder.created_at.desc())
    if not current_user.has_permission("*"):
        factory_ids=[f.id for f in current_user.factories]
        available_jobs=available_jobs.filter(JobOrder.factory_id.in_(factory_ids))
    editing_lot=db.session.get(Lot,request.args.get("edit")) if request.args.get("edit") else None
    if editing_lot and not can_access_factory(editing_lot.factory_id): abort(403)
    tab=request.args.get("tab") or ("edit" if editing_lot else "view")
    return render_template("production/lots.html",lots=db.session.execute(stmt).scalars().all(),jobs=available_jobs.all(),editing_lot=editing_lot,tab=tab)

@bp.post("/lots/create")
@permission_required("production.manage")
def create_lot_from_list():
    job=db.get_or_404(JobOrder,request.form.get("job_order_id"))
    if not can_access_factory(job.factory_id): abort(403)
    number=next_lot_number()
    try: quantity=int(request.form.get("quantity", 0))
    except ValueError: quantity=0
    already=sum(l.quantity for l in job.lots)
    completion=request.form.get("planned_completion", "").strip()
    try: planned_completion=datetime.fromisoformat(completion) if completion else None
    except ValueError: planned_completion=None
    if not number or quantity<1 or already+quantity>job.planned_quantity:
        flash("Enter a lot number and a positive quantity that fits within the job order quantity.","danger")
    elif completion and planned_completion is None:
        flash("Enter a valid planned completion date.","danger")
    else:
        lot=Lot(factory_id=job.factory_id,job_order_id=job.id,number=number,item=request.form.get("item", "").strip() or job.item,quantity=quantity,planned_completion=planned_completion,status=request.form.get("status", "Released").strip() or "Released")
        db.session.add(lot); record("CREATE","Lot",lot.id,{"number":number,"quantity":quantity},job.factory_id); db.session.commit(); flash(f"Lot {number} created.","success")
    return redirect(url_for("production.lots",tab="view"))

@bp.get("/console")
@permission_required("production.execute")
def console():
    stmt=select(Lot).where(Lot.status.in_(["Released","In Progress","Hold","Rework"])).order_by(Lot.created_at)
    if not current_user.has_permission("*"): stmt=stmt.where(Lot.factory_id.in_([f.id for f in current_user.factories]))
    from ..models import Equipment
    lots=db.session.execute(stmt).scalars().all()
    completed={lot.id:set(db.session.scalars(select(Operation.process_id).where(Operation.lot_id==lot.id,Operation.status=="Completed")).all()) for lot in lots}
    return render_template("production/console.html",lots=lots,equipment=Equipment.query.filter_by(active=True).all(),completed_processes=completed)

@bp.get("/shopfloor")
@permission_required("production.execute")
def shopfloor():
    lot_query=Lot.query.filter_by(active=True).order_by(Lot.created_at.desc())
    if not current_user.has_permission("*"):
        factory_ids=[f.id for f in current_user.factories]
        lot_query=lot_query.filter(Lot.factory_id.in_(factory_ids))
    lots=lot_query.all()
    lot_ids=[lot.id for lot in lots]
    operations=Operation.query.filter(Operation.lot_id.in_(lot_ids)).all() if lot_ids else []
    metrics={
        "planned_samples":sum(lot.quantity for lot in lots),
        "actual_samples":sum(operation.input_qty for operation in operations),
        "ok_quantity":sum(operation.good_qty for operation in operations),
        "not_ok_quantity":sum(operation.rejected_qty for operation in operations),
    }
    return render_template("production/shopfloor.html",metrics=metrics)

@bp.post("/lots/<lot_id>/move")
@permission_required("production.execute")
def move(lot_id):
    lot=db.get_or_404(Lot,lot_id)
    if not can_access_factory(lot.factory_id): abort(403)
    try: move_lot(lot_id,int(request.form["destination_step"]),int(request.form["quantity"]),request.form.get("reason","").strip(),current_user); db.session.commit(); flash("Lot moved.","success")
    except (WorkflowError,ValueError,KeyError) as e: db.session.rollback(); flash(str(e),"danger")
    return redirect(url_for("production.console"))

@bp.post("/lots/<lot_id>/complete")
@permission_required("production.execute")
def complete(lot_id):
    lot=db.get_or_404(Lot,lot_id)
    if not can_access_factory(lot.factory_id): abort(403)
    try:
        step=lot.job_order.route.steps[lot.current_step]
        schema=json.loads(step.process.form_schema or "[]")
        params={field["name"]:request.form.get("param_"+field["name"],"") for field in schema if field.get("name")}
        for field in schema:
            if field.get("required") and not params.get(field.get("name")): raise WorkflowError(f"{field.get('label',field.get('name'))} is required.")
        op=complete_operation(lot_id,int(request.form["input_qty"]),int(request.form["good_qty"]),int(request.form["rejected_qty"]),int(request.form["rework_qty"]),current_user,request.form.get("equipment_id") or None,params,request.form.get("remarks"))
        db.session.commit(); flash("Operation recorded.","success")
    except (WorkflowError,ValueError,KeyError) as e: db.session.rollback(); flash(str(e),"danger")
    return redirect(url_for("production.console"))
