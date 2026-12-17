import json
from uuid import uuid4
from flask import Blueprint, render_template, request, redirect, url_for, flash, abort
from flask_login import current_user
from ..extensions import db
from ..models import Lot, Defect, Nonconformance, InspectionTemplate, InspectionResult, ReworkTransaction, ModuleSerial, Item, ProductionLine, Operation
from ..security.access import permission_required, can_access_factory
from ..services.audit import record
from ..services.workflows import record_inspection, create_rework, WorkflowError

bp=Blueprint("quality",__name__,url_prefix="/quality")

@bp.get("/")
@permission_required("quality.view")
def index():
    lots=Lot.query.order_by(Lot.created_at.desc()).all(); visible={f.id for f in current_user.factories}
    templates=InspectionTemplate.query.filter_by(active=True).all(); defects=Defect.query.filter_by(active=True).all(); ncs=Nonconformance.query.order_by(Nonconformance.created_at.desc()).all()
    if not current_user.has_permission("*"):
        lots=[l for l in lots if l.factory_id in visible]; templates=[t for t in templates if t.factory_id in visible]; defects=[d for d in defects if d.factory_id in visible]; ncs=[n for n in ncs if n.lot.factory_id in visible]
    inspections=InspectionResult.query.order_by(InspectionResult.created_at.desc()).all(); reworks=ReworkTransaction.query.order_by(ReworkTransaction.created_at.desc()).all()
    if not current_user.has_permission("*"):
        inspections=[i for i in inspections if i.lot_id in {l.id for l in lots}]; reworks=[r for r in reworks if r.lot_id in {l.id for l in lots}]
    editing_inspection=db.session.get(InspectionResult,request.args.get("edit_inspection")) if request.args.get("edit_inspection") else None
    editing_nc=db.session.get(Nonconformance,request.args.get("edit_nc")) if request.args.get("edit_nc") else None
    editing_rework=db.session.get(ReworkTransaction,request.args.get("edit_rework")) if request.args.get("edit_rework") else None
    if any(x and not can_access_factory(x.lot.factory_id if hasattr(x,"lot") else db.session.get(Lot,x.lot_id).factory_id) for x in [editing_inspection,editing_nc,editing_rework]): abort(403)
    inspection_values={i.id:json.loads(i.details or "{}") for i in inspections}
    scanned_serial=request.args.get("serial", "").strip()
    serial_entry=ModuleSerial.query.filter_by(serial_number=scanned_serial).first() if scanned_serial else None
    selected_lot_id=request.args.get("lot_id")
    lot=serial_entry.lot if serial_entry else db.session.get(Lot,selected_lot_id) if selected_lot_id else None
    if lot and not can_access_factory(lot.factory_id): abort(403)
    fg_item=db.session.get(Item,lot.job_order.product_id) if lot else None
    line=db.session.get(ProductionLine,lot.job_order.line_id) if lot and lot.job_order.line_id else None
    last_operation=Operation.query.filter_by(lot_id=lot.id).order_by(Operation.created_at.desc()).first() if lot else None
    route_steps=sorted(lot.job_order.route.steps,key=lambda step:step.sequence) if lot else []
    previous_process=route_steps[lot.current_step-1].process.name if lot and lot.current_step>0 and lot.current_step-1<len(route_steps) else "—"
    next_process=route_steps[lot.current_step].process.name if lot and lot.current_step<len(route_steps) else "Route complete" if lot else "—"
    lot_defects=Nonconformance.query.filter_by(lot_id=lot.id).order_by(Nonconformance.created_at.desc()).all() if lot else []
    defect_names={defect.id:defect.description for defect in defects}
    latest_nc=lot_defects[0] if lot_defects else None
    return render_template("quality/index.html",lots=lots,templates=templates,defects=defects,ncs=ncs,inspections=inspections,reworks=reworks,editing_inspection=editing_inspection,editing_nc=editing_nc,editing_rework=editing_rework,inspection_values=inspection_values,scanned_serial=scanned_serial,serial_entry=serial_entry,lot=lot,fg_item=fg_item,line=line,last_operation=last_operation,previous_process=previous_process,next_process=next_process,lot_defects=lot_defects,defect_names=defect_names,latest_nc=latest_nc)

@bp.post("/inspect")
@permission_required("quality.inspect")
def inspect():
    inspection=db.session.get(InspectionResult,request.form.get("inspection_id")) if request.form.get("inspection_id") else None
    lot=db.get_or_404(Lot,inspection.lot_id if inspection else request.form.get("lot_id"))
    if not can_access_factory(lot.factory_id): abort(403)
    action=request.form.get("action", "submit")
    if action=="move_ncm":
        defect_ids=[defect_id for defect_id in request.form.getlist("defect_id[]") if defect_id]
        if not defect_ids:
            flash("Add at least one defect before moving this inspection to NCM.","danger")
            return redirect(url_for("quality.index",serial=request.form.get("serial_number", ""),lot_id=lot.id))
        quantities=request.form.getlist("defect_quantity[]")
        grades=request.form.getlist("defect_grade[]")
        locations=request.form.getlist("defect_location[]")
        lines=request.form.getlist("defect_line[]")
        remarks=request.form.getlist("defect_remarks[]")
        for index,defect_id in enumerate(defect_ids):
            if not defect_id:
                continue
            defect=db.session.get(Defect,defect_id)
            if not defect or defect.factory_id!=lot.factory_id:
                abort(403)
            try: quantity=int(quantities[index]) if index<len(quantities) and quantities[index] else 1
            except ValueError: quantity=0
            if quantity<1:
                flash("Defect quantity must be positive.","danger")
                return redirect(url_for("quality.index",serial=request.form.get("serial_number", ""),lot_id=lot.id))
            row=Nonconformance(nc_number=f"NC{uuid4().hex[:12].upper()}",lot_id=lot.id,defect_id=defect.id,quantity=quantity,grade=grades[index] if index<len(grades) else None,location=locations[index] if index<len(locations) else None,line=lines[index] if index<len(lines) else None,remarks=remarks[index] if index<len(remarks) else None,reason=remarks[index] if index<len(remarks) else None,disposition="Hold")
            db.session.add(row)
            record("CREATE","Nonconformance",row.id,{"nc_number":row.nc_number,"defect":defect.code},lot.factory_id)
        lot.status="Hold"
        db.session.commit()
        flash("Defect records moved to NCM and the lot placed on hold.","success")
        return redirect(url_for("quality.index",serial=request.form.get("serial_number", ""),lot_id=lot.id))
    try:
        if inspection:
            inspection.result=request.form.get("result", "Pass"); inspection.details=json.dumps(_inspection_payload(request.form)); inspection.template_id=request.form.get("template_id") or None; inspection.remarks=request.form.get("remarks") or None; inspection.inspector_id=current_user.id
            record("UPDATE","InspectionResult",inspection.id,{},lot.factory_id)
        else: record_inspection(lot.id,request.form.get("result", "Pass"),_inspection_payload(request.form),current_user,request.form.get("template_id") or None,request.form.get("remarks"))
        db.session.commit(); flash("Inspection saved.","success")
    except WorkflowError as e: db.session.rollback(); flash(str(e),"danger")
    return redirect(url_for("quality.index"))

def _inspection_payload(form):
    return {
        "serial_number":form.get("serial_number", "").strip(),
        "current_fg_part_number":form.get("current_fg_part_number", "").strip(),
        "grade":form.get("grade", "").strip(),
        "watt_range":form.get("watt_range", "").strip(),
        "module_watt":form.get("module_watt", "").strip(),
        "new_fg_part_number":form.get("new_fg_part_number", "").strip(),
        "job_order":form.get("job_order", "").strip(),
        "item":form.get("item", "").strip(),
        "line":form.get("line", "").strip(),
        "machine_no":form.get("machine_no", "").strip(),
        "previous_route":form.get("previous_route", "").strip(),
        "next_route":form.get("next_route", "").strip(),
        "show_all_defects":form.get("show_all_defects") == "on",
        "nc_number":form.get("nc_number", "").strip(),
        "reinspection":form.get("reinspection") == "on",
        "remarks":form.get("remarks", "").strip(),
        "printer_name":form.get("printer_name", "").strip(),
        "label_type":form.get("label_type", "").strip(),
        "defects":[{"id":defect_id,"grade":grade,"location":location,"line":line,"remarks":remark} for defect_id,grade,location,line,remark in zip(form.getlist("defect_id[]"),form.getlist("defect_grade[]"),form.getlist("defect_location[]"),form.getlist("defect_line[]"),form.getlist("defect_remarks[]")) if defect_id]
    }

@bp.post("/nonconformance")
@permission_required("quality.inspect")
def nonconformance():
    row=db.session.get(Nonconformance,request.form.get("nc_id")) if request.form.get("nc_id") else None
    lot=db.get_or_404(Lot,row.lot_id if row else request.form.get("lot_id")); quantity=int(request.form.get("quantity",0))
    if not can_access_factory(lot.factory_id): abort(403)
    defect=db.session.get(Defect,request.form.get("defect_id"))
    if row and row.status!="Open": flash("Only open nonconformances can be edited.","danger")
    elif quantity<1 or quantity>lot.quantity: flash("Defect quantity must be between 1 and available lot quantity.","danger")
    elif not defect or defect.factory_id!=lot.factory_id: flash("Select a defect configured for this factory.","danger")
    else:
        nc=row or Nonconformance(lot_id=lot.id); nc.defect_id=request.form["defect_id"]; nc.quantity=quantity; nc.disposition=request.form.get("disposition","Hold"); nc.reason=request.form.get("reason") or None; lot.status="Hold"; db.session.add(nc); record("UPDATE" if row else "CREATE","Nonconformance",nc.id,{"quantity":quantity},lot.factory_id); db.session.commit(); flash("Nonconformance saved and lot placed on hold.","success")
    return redirect(url_for("quality.index"))

@bp.post("/rework")
@permission_required("quality.rework")
def rework():
    row=db.session.get(ReworkTransaction,request.form.get("rework_id")) if request.form.get("rework_id") else None
    lot=db.get_or_404(Lot,row.lot_id if row else request.form.get("lot_id"))
    if not can_access_factory(lot.factory_id): abort(403)
    try:
        if row:
            quantity=int(request.form["quantity"])
            if quantity<1 or quantity>lot.quantity: raise WorkflowError("Rework quantity must be between 1 and the lot quantity.")
            row.quantity=quantity; row.action=request.form["action"]; row.reason=request.form.get("reason","").strip(); record("UPDATE","ReworkTransaction",row.id,{},lot.factory_id)
        else: create_rework(lot.id,None,int(request.form["quantity"]),request.form["action"],request.form.get("reason","").strip(),current_user)
        db.session.commit(); flash("Rework transaction saved.","success")
    except (WorkflowError,ValueError) as e: db.session.rollback(); flash(str(e),"danger")
    return redirect(url_for("quality.index"))

@bp.post("/inspections/<row_id>/delete")
@permission_required("quality.inspect")
def delete_inspection(row_id):
    row=db.get_or_404(InspectionResult,row_id); lot=db.get_or_404(Lot,row.lot_id)
    if not can_access_factory(lot.factory_id): abort(403)
    db.session.delete(row); record("DELETE","InspectionResult",row.id,{},lot.factory_id); db.session.commit(); flash("Inspection deleted.","success")
    return redirect(url_for("quality.index"))

@bp.post("/nonconformances/<row_id>/delete")
@permission_required("quality.inspect")
def delete_nonconformance(row_id):
    row=db.get_or_404(Nonconformance,row_id)
    if not can_access_factory(row.lot.factory_id): abort(403)
    if row.status!="Open": flash("Only open nonconformances can be deleted.","danger")
    elif ReworkTransaction.query.filter_by(nonconformance_id=row.id).first(): flash("A nonconformance linked to rework cannot be deleted.","danger")
    else:
        lot=row.lot; db.session.delete(row); record("DELETE","Nonconformance",row.id,{},lot.factory_id); db.session.commit(); flash("Nonconformance deleted.","success")
    return redirect(url_for("quality.index"))

@bp.post("/reworks/<row_id>/delete")
@permission_required("quality.rework")
def delete_rework(row_id):
    row=db.get_or_404(ReworkTransaction,row_id); lot=db.get_or_404(Lot,row.lot_id)
    if not can_access_factory(lot.factory_id): abort(403)
    db.session.delete(row)
    if lot.status=="Rework" and ReworkTransaction.query.filter(ReworkTransaction.lot_id==lot.id,ReworkTransaction.id!=row.id).count()==0: lot.status="In Progress"
    record("DELETE","ReworkTransaction",row.id,{},lot.factory_id); db.session.commit(); flash("Rework transaction deleted.","success")
    return redirect(url_for("quality.index"))
