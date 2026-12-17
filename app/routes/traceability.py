import json
from uuid import uuid4
from flask import Blueprint, render_template, request, abort, redirect, url_for, flash
from flask_login import current_user
from sqlalchemy import select
from ..extensions import db
from ..models import ModuleSerial, Lot, JobOrder, MaterialBatch, MaterialConsumption, CellIdentity, Operation, InspectionResult, GenealogyLink, Item, Factory, Defect, Nonconformance, ProductionLine
from ..security.access import can_access_factory, permission_required
from ..services.audit import record

bp=Blueprint("traceability",__name__,url_prefix="/traceability")

@bp.get("/cell-inspection")
@permission_required("production.execute")
def cell_inspection():
    serial_number=request.args.get("serial", "").strip()
    serial_entry=ModuleSerial.query.filter_by(serial_number=serial_number).first() if serial_number else None
    job=db.session.get(JobOrder,serial_entry.job_order_id) if serial_entry else db.session.get(JobOrder,request.args.get("job_id")) if request.args.get("job_id") else None
    selected_lot_id=request.args.get("lot_id")
    lot=serial_entry.lot if serial_entry else db.session.get(Lot,selected_lot_id) if selected_lot_id else (job.lots[0] if job and job.lots else None)
    if job and not can_access_factory(job.factory_id): abort(403)
    if lot and not can_access_factory(lot.factory_id): abort(403)
    if lot and job and lot.job_order_id!=job.id: abort(400)
    visible_factory_ids={factory.id for factory in current_user.factories}
    job_query=JobOrder.query.filter_by(active=True).order_by(JobOrder.created_at.desc())
    lot_query=Lot.query.order_by(Lot.created_at.desc())
    if not current_user.has_permission("*"):
        job_query=job_query.filter(JobOrder.factory_id.in_(visible_factory_ids))
        lot_query=lot_query.filter(Lot.factory_id.in_(visible_factory_ids))
    jobs=job_query.limit(300).all()
    lots=lot_query.filter(Lot.job_order_id==job.id).all() if job else []
    production_line=db.session.get(ProductionLine,job.line_id) if job and job.line_id else None
    last_operation=Operation.query.filter_by(lot_id=lot.id).order_by(Operation.created_at.desc()).first() if lot else None
    steps=sorted(job.route.steps,key=lambda step:step.sequence) if job else []
    process=steps[lot.current_step].process if lot and lot.current_step<len(steps) else None
    module_specs={"type":job.module_type if job else "","wattage":job.module_wattage if job else "","country":job.module_country if job else "","bus_bar":job.module_bus_bar if job else "","description":job.module_description if job else ""}
    configured_cell_quantity=sum(batch.quantity or 0 for batch in job.cell_batches) if job else 0
    cell_query=CellIdentity.query.filter(CellIdentity.lot_id.in_([row.id for row in lots])) if lots else CellIdentity.query.filter(False)
    cell_records=cell_query.order_by(CellIdentity.created_at.desc()).all()
    recorded_cell_quantity=sum(row.quantity or 0 for row in cell_records)
    pending_quantity=max(configured_cell_quantity-recorded_cell_quantity,0)
    if serial_entry:
        cell_records=[row for row in cell_records if row.module_serial_id==serial_entry.id or row.module_serial_id is None]
    serial_ids={row.module_serial_id for row in cell_records if row.module_serial_id}
    cell_serials={serial.id:serial.serial_number for serial in ModuleSerial.query.filter(ModuleSerial.id.in_(serial_ids)).all()} if serial_ids else {}
    return render_template("traceability/cell_inspection.html",serial_number=serial_number,serial_entry=serial_entry,job=job,lot=lot,jobs=jobs,lots=lots,production_line=production_line,last_operation=last_operation,process=process,module_specs=module_specs,cell_records=cell_records,pending_quantity=pending_quantity,recorded_cell_quantity=recorded_cell_quantity,cell_serials=cell_serials)

@bp.post("/cell-inspection/submit")
@permission_required("production.execute")
def submit_cell_inspection():
    lot=db.get_or_404(Lot,request.form.get("lot_id"))
    if not can_access_factory(lot.factory_id): abort(403)
    serial_number=request.form.get("serial_number", "").strip()
    serial_entry=ModuleSerial.query.filter_by(serial_number=serial_number).first() if serial_number else None
    if serial_entry and (serial_entry.lot_id!=lot.id or serial_entry.job_order_id!=lot.job_order_id): abort(400)
    cell_id=(request.form.get("cell_number") or request.form.get("cell_id") or "").strip()
    if not cell_id:
        flash("Cell ID is required.","danger")
        return redirect(url_for("traceability.cell_inspection",job_id=lot.job_order_id,lot_id=lot.id,serial=serial_number))
    if CellIdentity.query.filter_by(cell_id=cell_id).first():
        flash("This Cell ID has already been recorded.","danger")
        return redirect(url_for("traceability.cell_inspection",job_id=lot.job_order_id,lot_id=lot.id,serial=serial_number))
    try:
        quantity=int(request.form.get("cell_quantity", 0))
        efficiency=float(request.form["cell_efficiency"]) if request.form.get("cell_efficiency", "").strip() else None
    except ValueError:
        quantity=0; efficiency=None
    if quantity<1:
        flash("Cell quantity must be a positive number.","danger")
        return redirect(url_for("traceability.cell_inspection",job_id=lot.job_order_id,lot_id=lot.id,serial=serial_number))
    configured=sum(batch.quantity or 0 for batch in lot.job_order.cell_batches)
    recorded=sum(row.quantity or 0 for row in CellIdentity.query.filter(CellIdentity.lot_id.in_([item.id for item in lot.job_order.lots])).all()) if lot.job_order.lots else 0
    pending=max(configured-recorded,0)
    if pending and quantity>pending:
        flash(f"Cell quantity cannot exceed the pending quantity of {pending}.","danger")
        return redirect(url_for("traceability.cell_inspection",job_id=lot.job_order_id,lot_id=lot.id,serial=serial_number))
    row=CellIdentity(cell_id=cell_id,lot_id=lot.id,module_serial_id=serial_entry.id if serial_entry else None,cell_type=request.form.get("cell_type", "").strip() or None,tabber=request.form.get("tabber", "").strip() or None,quantity=quantity,efficiency=efficiency,technology=request.form.get("technology", "").strip() or None,country=request.form.get("country", "").strip() or None,grade=request.form.get("grade", "").strip() or None,description=request.form.get("description", "").strip() or None,operator_layup_1=request.form.get("operator_layup_1", "").strip() or None,operator_layup_2=request.form.get("operator_layup_2", "").strip() or None,operator_stringing_1=request.form.get("operator_stringing_1", "").strip() or None,operator_stringing_2=request.form.get("operator_stringing_2", "").strip() or None)
    db.session.add(row)
    record("CELL_INSPECTION","CellIdentity",row.id,{"cell_id":cell_id,"quantity":quantity,"serial_number":serial_number},lot.factory_id)
    db.session.commit()
    flash("Cell inspection submitted.","success")
    return redirect(url_for("traceability.cell_inspection",job_id=lot.job_order_id,lot_id=lot.id,serial=serial_number))

@bp.get("/wip-trace")
@permission_required("production.execute")
def wip_trace():
    serial_number=request.args.get("serial", "").strip()
    selected_lot_id=request.args.get("lot_id")
    serial_entry=ModuleSerial.query.filter_by(serial_number=serial_number).first() if serial_number else None
    lot=serial_entry.lot if serial_entry else db.session.get(Lot,selected_lot_id) if selected_lot_id else None
    if lot and not can_access_factory(lot.factory_id): abort(403)
    fg_item=db.session.get(Item,lot.job_order.product_id) if lot else None
    visible_factory_ids={factory.id for factory in current_user.factories}
    lot_query=Lot.query.order_by(Lot.created_at.desc())
    defect_query=Defect.query.filter_by(active=True).order_by(Defect.code)
    if not current_user.has_permission("*"):
        lot_query=lot_query.filter(Lot.factory_id.in_(visible_factory_ids))
        defect_query=defect_query.filter(Defect.factory_id.in_(visible_factory_ids))
    defects=defect_query.all()
    if lot:
        defects=[defect for defect in defects if defect.factory_id==lot.factory_id]
    last_operation=Operation.query.filter_by(lot_id=lot.id).order_by(Operation.created_at.desc()).first() if lot else None
    steps=sorted(lot.job_order.route.steps,key=lambda step:step.sequence) if lot else []
    process=steps[lot.current_step].process if lot and lot.current_step<len(steps) else None
    previous_route=steps[lot.current_step-1].process.name if lot and lot.current_step>0 and lot.current_step-1<len(steps) else "—"
    next_route=steps[lot.current_step+1].process.name if lot and lot.current_step+1<len(steps) else "—"
    production_line=db.session.get(ProductionLine,lot.job_order.line_id) if lot and lot.job_order.line_id else None
    line_name=production_line.name if production_line else ""
    equipment=last_operation.equipment if last_operation else None
    lot_defects=Nonconformance.query.filter_by(lot_id=lot.id).order_by(Nonconformance.created_at.desc()).all() if lot else []
    defect_names={defect.id:defect.description for defect in defects}
    return render_template("traceability/wip_trace.html",serial_number=serial_number,serial_entry=serial_entry,lot=lot,fg_item=fg_item,lots=lot_query.limit(200).all(),defects=defects,last_operation=last_operation,process=process,previous_route=previous_route,next_route=next_route,line_name=line_name,equipment=equipment,produced_quantity=last_operation.input_qty if last_operation else 0,ok_quantity=last_operation.good_qty if last_operation else 0,rework_quantity=last_operation.rework_qty if last_operation else 0,lot_defects=lot_defects,defect_names=defect_names)

@bp.post("/wip-trace/submit")
@permission_required("production.execute")
def submit_wip_trace():
    lot=db.get_or_404(Lot,request.form.get("lot_id"))
    if not can_access_factory(lot.factory_id): abort(403)
    defect_ids=[value for value in request.form.getlist("defect_id[]") if value]
    grades=request.form.getlist("defect_grade[]")
    locations=request.form.getlist("defect_location[]")
    lines=request.form.getlist("defect_line[]")
    remarks=request.form.getlist("defect_remarks[]")
    defects_data=[]
    for index,defect_id in enumerate(defect_ids):
        defect=db.session.get(Defect,defect_id)
        if not defect or defect.factory_id!=lot.factory_id: abort(403)
        defects_data.append({"id":defect.id,"grade":grades[index] if index<len(grades) else "","location":locations[index] if index<len(locations) else "","line":lines[index] if index<len(lines) else "","remarks":remarks[index] if index<len(remarks) else ""})
    payload={"serial_number":request.form.get("serial_number", "").strip(),"job_order":lot.job_order.number,"item":lot.item or "","line":request.form.get("production_line", "").strip(),"machine_no":request.form.get("equipment", "").strip(),"previous_route":request.form.get("previous_route", "").strip(),"next_route":request.form.get("next_route", "").strip(),"stage":request.form.get("stage", "").strip(),"production_line":request.form.get("production_line", "").strip(),"equipment":request.form.get("equipment", "").strip(),"process":request.form.get("process", "").strip(),"production_target":request.form.get("production_target", "").strip(),"produced_quantity":request.form.get("produced_quantity", "").strip(),"wip":request.form.get("wip", "").strip(),"ok_quantity":request.form.get("ok_quantity", "").strip(),"rework_moved_quantity":request.form.get("rework_moved_quantity", "").strip(),"show_all_defects":request.form.get("show_all_defects")=="on","nc_number":request.form.get("nc_number", "").strip(),"reinspection":request.form.get("reinspection")=="on","remarks":request.form.get("remarks", "").strip(),"defects":defects_data}
    result=InspectionResult(lot_id=lot.id,inspector_id=current_user.id,result="Pass",details=json.dumps(payload),remarks=payload["remarks"] or None)
    db.session.add(result)
    for index,entry in enumerate(defects_data):
        row=Nonconformance(nc_number=f"NC{uuid4().hex[:12].upper()}",lot_id=lot.id,defect_id=entry["id"],quantity=1,grade=entry["grade"] or None,location=entry["location"] or None,line=entry["line"] or None,remarks=entry["remarks"] or None,reason=entry["remarks"] or None,disposition="Hold")
        db.session.add(row)
        record("CREATE","Nonconformance",row.id,{"nc_number":row.nc_number,"defect_id":entry["id"]},lot.factory_id)
    if defects_data: lot.status="Hold"
    record("CREATE","InspectionResult",result.id,{"result":"Pass","wip_trace":True,"defects":len(defects_data)},lot.factory_id)
    db.session.commit()
    flash("WIP trace submitted." if not defects_data else "WIP trace submitted and defects sent to NCM.","success")
    return redirect(url_for("traceability.wip_trace",serial=payload["serial_number"],lot_id=lot.id))

@bp.get("/")
@permission_required("traceability.view")
def search():
    q=request.args.get("q","").strip(); serials=[]; lots=[]; batches=[]
    if q:
        serials=db.session.execute(select(ModuleSerial).where(ModuleSerial.serial_number.contains(q)).limit(100)).scalars().all()
        lots=db.session.execute(select(Lot).where(Lot.number.contains(q)).limit(100)).scalars().all()
        jobs=db.session.execute(select(JobOrder).where(JobOrder.number.contains(q)).limit(100)).scalars().all()
        lots += [lot for job in jobs for lot in job.lots]
        batches=db.session.execute(select(MaterialBatch).where(MaterialBatch.batch_number.contains(q)).limit(100)).scalars().all()
        permitted={f.id for f in current_user.factories}
        if not current_user.has_permission("*"):
            serials=[s for s in serials if s.lot.factory_id in permitted]
            lots=[l for l in lots if l.factory_id in permitted]
            batches=[b for b in batches if b.factory_id in permitted]
    permitted={f.id for f in current_user.factories}
    lot_query=Lot.query.order_by(Lot.created_at.desc())
    batch_query=MaterialBatch.query.order_by(MaterialBatch.created_at.desc())
    if not current_user.has_permission("*"):
        lot_query=lot_query.filter(Lot.factory_id.in_(permitted)); batch_query=batch_query.filter(MaterialBatch.factory_id.in_(permitted))
    permitted_factories=Factory.query.filter(Factory.id.in_(permitted)).all() if not current_user.has_permission("*") else Factory.query.filter_by(active=True).all()
    all_lots=lot_query.limit(100).all(); all_batches=batch_query.limit(100).all()
    cells=CellIdentity.query.order_by(CellIdentity.created_at.desc()).limit(100).all(); consumptions=MaterialConsumption.query.order_by(MaterialConsumption.created_at.desc()).limit(100).all()
    if not current_user.has_permission("*"):
        visible={l.id for l in all_lots}; cells=[c for c in cells if c.lot_id in visible]; consumptions=[c for c in consumptions if c.lot_id in visible]
    return render_template("traceability/search.html",q=q,serials=serials,lots=lots,batches=batches,all_lots=all_lots,all_batches=all_batches,items=Item.query.filter_by(active=True).all(),factories=permitted_factories,cells=cells,consumptions=consumptions)

@bp.post("/materials")
@permission_required("traceability.manage")
def consume_material():
    lot=db.get_or_404(Lot,request.form.get("lot_id")); batch=db.get_or_404(MaterialBatch,request.form.get("batch_id"))
    if not can_access_factory(lot.factory_id) or batch.factory_id!=lot.factory_id: abort(403)
    try: quantity=float(request.form.get("quantity",0))
    except ValueError: quantity=0
    if quantity<=0: flash("Consumption quantity must be positive.","danger")
    else:
        row=MaterialConsumption(lot_id=lot.id,batch_id=batch.id,quantity=quantity); db.session.add(row); db.session.flush(); record("CONSUME","MaterialConsumption",row.id,{"quantity":quantity,"batch":batch.batch_number},lot.factory_id); db.session.commit(); flash("Material consumption recorded.","success")
    return redirect(url_for("traceability.search"))

@bp.post("/batches")
@permission_required("traceability.manage")
def create_batch():
    factory_id=request.form.get("factory_id")
    if not can_access_factory(factory_id): abort(403)
    row=MaterialBatch(item_id=request.form["item_id"],factory_id=factory_id,batch_number=request.form["batch_number"].strip(),supplier=request.form.get("supplier"))
    db.session.add(row); db.session.flush(); record("CREATE","MaterialBatch",row.id,{"batch_number":row.batch_number},factory_id); db.session.commit(); flash("Material batch created.","success")
    return redirect(url_for("traceability.search"))

@bp.post("/cells")
@permission_required("traceability.manage")
def record_cell():
    lot=db.get_or_404(Lot,request.form.get("lot_id"))
    if not can_access_factory(lot.factory_id): abort(403)
    cell_id=request.form.get("cell_id","").strip()
    if not cell_id: flash("Cell ID is required.","danger")
    elif CellIdentity.query.filter_by(cell_id=cell_id).first(): flash("Cell ID has already been recorded.","danger")
    else:
        batch=db.session.get(MaterialBatch,request.form.get("batch_id")) if request.form.get("batch_id") else None
        if batch and batch.factory_id!=lot.factory_id: abort(403)
        row=CellIdentity(cell_id=cell_id,batch_id=batch.id if batch else None,lot_id=lot.id); db.session.add(row); db.session.flush(); record("TRACE_CELL","CellIdentity",row.id,{"cell_id":cell_id},lot.factory_id); db.session.commit(); flash("Cell genealogy recorded.","success")
    return redirect(url_for("traceability.search"))

@bp.post("/batches/<row_id>/edit")
@permission_required("traceability.manage")
def edit_batch(row_id):
    row=db.get_or_404(MaterialBatch,row_id)
    if not can_access_factory(row.factory_id): abort(403)
    item=db.get_or_404(Item,request.form.get("item_id")); number=request.form.get("batch_number","").strip()
    if not number: flash("Batch number is required.","danger")
    else:
        row.item_id=item.id; row.batch_number=number; row.supplier=request.form.get("supplier") or None
        record("UPDATE","MaterialBatch",row.id,{"batch_number":number},row.factory_id); db.session.commit(); flash("Material batch updated.","success")
    return redirect(url_for("traceability.search"))

@bp.post("/batches/<row_id>/delete")
@permission_required("traceability.manage")
def delete_batch(row_id):
    row=db.get_or_404(MaterialBatch,row_id)
    if not can_access_factory(row.factory_id): abort(403)
    if row.consumptions or CellIdentity.query.filter_by(batch_id=row.id).first(): flash("A batch with recorded genealogy cannot be deleted.","danger")
    else:
        record("DELETE","MaterialBatch",row.id,{"batch_number":row.batch_number},row.factory_id); db.session.delete(row); db.session.commit(); flash("Material batch deleted.","success")
    return redirect(url_for("traceability.search"))

@bp.post("/cells/<row_id>/delete")
@permission_required("traceability.manage")
def delete_cell(row_id):
    row=db.get_or_404(CellIdentity,row_id); lot=db.get_or_404(Lot,row.lot_id)
    if not can_access_factory(lot.factory_id): abort(403)
    if row.module_serial_id: flash("A cell identity linked to a finished module cannot be deleted.","danger")
    else: record("DELETE","CellIdentity",row.id,{"cell_id":row.cell_id},lot.factory_id); db.session.delete(row); db.session.commit(); flash("Cell identity deleted.","success")
    return redirect(url_for("traceability.search"))

@bp.post("/cells/<row_id>/edit")
@permission_required("traceability.manage")
def edit_cell(row_id):
    row=db.get_or_404(CellIdentity,row_id); old_lot=db.get_or_404(Lot,row.lot_id)
    lot=db.get_or_404(Lot,request.form.get("lot_id")); cell_id=request.form.get("cell_id","").strip()
    if not can_access_factory(old_lot.factory_id) or not can_access_factory(lot.factory_id): abort(403)
    if row.module_serial_id: flash("A cell identity linked to a finished module cannot be edited.","danger"); return redirect(url_for("traceability.search"))
    duplicate=CellIdentity.query.filter(CellIdentity.cell_id==cell_id,CellIdentity.id!=row.id).first()
    batch=db.session.get(MaterialBatch,request.form.get("batch_id")) if request.form.get("batch_id") else None
    if not cell_id or duplicate: flash("Cell ID is required and must be unique.","danger")
    elif batch and batch.factory_id!=lot.factory_id: abort(403)
    else:
        row.cell_id=cell_id; row.lot_id=lot.id; row.batch_id=batch.id if batch else None
        record("UPDATE","CellIdentity",row.id,{"cell_id":cell_id},lot.factory_id); db.session.commit(); flash("Cell identity updated.","success")
    return redirect(url_for("traceability.search"))

@bp.post("/consumptions/<row_id>/delete")
@permission_required("traceability.manage")
def delete_consumption(row_id):
    row=db.get_or_404(MaterialConsumption,row_id); lot=db.get_or_404(Lot,row.lot_id)
    if not can_access_factory(lot.factory_id): abort(403)
    record("DELETE","MaterialConsumption",row.id,{"quantity":row.quantity},lot.factory_id); db.session.delete(row); db.session.commit(); flash("Material consumption deleted.","success")
    return redirect(url_for("traceability.search"))

@bp.post("/consumptions/<row_id>/edit")
@permission_required("traceability.manage")
def edit_consumption(row_id):
    row=db.get_or_404(MaterialConsumption,row_id); old_lot=db.get_or_404(Lot,row.lot_id)
    lot=db.get_or_404(Lot,request.form.get("lot_id")); batch=db.get_or_404(MaterialBatch,request.form.get("batch_id"))
    if not can_access_factory(old_lot.factory_id) or not can_access_factory(lot.factory_id) or batch.factory_id!=lot.factory_id: abort(403)
    try: quantity=float(request.form.get("quantity",0))
    except ValueError: quantity=0
    if quantity<=0: flash("Consumption quantity must be positive.","danger")
    else:
        row.lot_id=lot.id; row.batch_id=batch.id; row.quantity=quantity
        record("UPDATE","MaterialConsumption",row.id,{"quantity":quantity},lot.factory_id); db.session.commit(); flash("Material consumption updated.","success")
    return redirect(url_for("traceability.search"))

@bp.get("/serial/<serial_id>")
@permission_required("traceability.view")
def serial_detail(serial_id):
    serial=db.get_or_404(ModuleSerial,serial_id)
    if not can_access_factory(serial.lot.factory_id): abort(403)
    ops=Operation.query.filter_by(lot_id=serial.lot_id).order_by(Operation.created_at).all()
    inspections=InspectionResult.query.filter_by(lot_id=serial.lot_id).order_by(InspectionResult.created_at).all()
    links=GenealogyLink.query.filter_by(serial_id=serial.id).all()
    materials=MaterialConsumption.query.filter_by(lot_id=serial.lot_id).all()
    cells=CellIdentity.query.filter_by(lot_id=serial.lot_id).all()
    return render_template("traceability/detail.html",serial=serial,operations=ops,inspections=inspections,links=links,materials=materials,cells=cells)
