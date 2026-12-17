import json
from flask import Blueprint, render_template, request, redirect, url_for, flash, abort
from flask_login import current_user
from sqlalchemy import select
from ..extensions import db
from ..models import Company, Factory, Department, Employee, Role, Permission, User, Item, ItemCategory, Process, ProductionLine, Shift, Equipment, ManufacturingRoute, RouteStep, Defect, InspectionTemplate
from ..security.access import permission_required
from ..services.audit import record

bp = Blueprint("admin", __name__, url_prefix="/admin")

@bp.get("/")
@permission_required("admin.view")
def index(): return render_template("administration/index.html")

@bp.route("/users", methods=["GET", "POST"])
@permission_required("users.manage")
def users():
    editing=db.session.get(User,request.args.get("edit") or request.form.get("edit_id")) if (request.args.get("edit") or request.form.get("edit_id")) else None
    if request.method == "POST":
        from werkzeug.security import generate_password_hash
        username=request.form.get("username", "").strip(); email=request.form.get("email", "").strip(); password=request.form.get("password", "")
        if (not editing and len(password)<8) or (password and len(password)<8): flash("Temporary password must contain at least 8 characters.", "danger")
        elif User.query.filter(User.username==username,User.id!=(editing.id if editing else "")).first() or User.query.filter(User.email==email,User.id!=(editing.id if editing else "")).first(): flash("Username or email is already in use.", "danger")
        else:
            user=editing or User(username=username,email=email,password_hash=generate_password_hash(password))
            user.username=username; user.email=email
            if password: user.password_hash=generate_password_hash(password)
            role=db.session.get(Role,request.form.get("role_id")); factory=db.session.get(Factory,request.form.get("factory_id"))
            user.roles=[role] if role else []; user.factories=[factory] if factory else []
            db.session.add(user); record("UPDATE" if editing else "CREATE","User",user.id,{"username":username}); db.session.commit(); flash("User saved.","success"); return redirect(url_for("admin.users"))
    return render_template("administration/users.html", users=User.query.order_by(User.username).all(), roles=Role.query.filter_by(active=True).all(), factories=Factory.query.filter_by(active=True).all(),editing=editing)

@bp.post("/users/<user_id>/toggle")
@permission_required("users.manage")
def toggle_user(user_id):
    user=db.get_or_404(User,user_id)
    if user.id == current_user.id: flash("You cannot deactivate your own account.","warning")
    else: user.active=not user.active; record("STATUS_CHANGE","User",user.id,{"active":user.active}); db.session.commit()
    return redirect(url_for("admin.users"))

@bp.post("/users/<user_id>/delete")
@permission_required("users.manage")
def delete_user(user_id):
    user=db.get_or_404(User,user_id)
    if user.id==current_user.id: flash("You cannot delete your own account.","warning")
    else:
        for role in list(user.roles): user.roles.remove(role)
        user.factories.clear(); record("DELETE","User",user.id,{"username":user.username}); db.session.delete(user); db.session.commit(); flash("User permanently deleted.","success")
    return redirect(url_for("admin.users"))

@bp.route("/roles", methods=["GET","POST"])
@permission_required("roles.manage")
def roles():
    editing=db.session.get(Role,request.args.get("edit") or request.form.get("edit_id")) if (request.args.get("edit") or request.form.get("edit_id")) else None
    if request.method=="POST":
        name=request.form.get("name","").strip()
        if not name: flash("Role name is required.","danger")
        elif Role.query.filter(Role.name==name,Role.id!=(editing.id if editing else ""),Role.active.is_(True)).first(): flash("That role already exists.","danger")
        else:
            role=editing or Role.query.filter_by(name=name,active=False).first() or Role(name=name); role.name=name; role.description=request.form.get("description"); role.active=True; role.permissions=[db.session.get(Permission,p) for p in request.form.getlist("permissions") if db.session.get(Permission,p)]
            db.session.add(role); record("UPDATE" if editing else "CREATE","Role",role.id,{"name":name}); db.session.commit(); flash("Role saved.","success"); return redirect(url_for("admin.roles"))
    return render_template("administration/roles.html",roles=Role.query.filter_by(active=True).order_by(Role.name).all(),permissions=Permission.query.order_by(Permission.code).all(),editing=editing)

@bp.post("/roles/<role_id>/delete")
@permission_required("roles.manage")
def delete_role(role_id):
    role=db.get_or_404(Role,role_id)
    role_name=role.name
    for user in list(role.users): user.roles.remove(role)
    role.permissions.clear()
    record("DELETE","Role",role.id,{"name":role_name}); db.session.delete(role); db.session.commit(); flash("Role deleted.","success")
    return redirect(url_for("admin.roles"))

@bp.route("/master/<entity>", methods=["GET","POST"])
@permission_required("master.manage")
def master(entity):
    configs={"companies":(Company,["code","name","address","contact"]),"factories":(Factory,["code","name","company_id","address","location","timezone"]),"departments":(Department,["factory_id","code","name"]),"employees":(Employee,["factory_id","employee_code","name","designation","contact"]),"categories":(ItemCategory,["code","name"]),"items":(Item,["code","name","uom","item_type","description"]),"processes":(Process,["factory_id","code","name","category","form_schema"]),"lines":(ProductionLine,["factory_id","code","name"]),"shifts":(Shift,["factory_id","name","start_time","end_time"]),"equipment":(Equipment,["factory_id","code","name","manufacturer","model"]),"defects":(Defect,["factory_id","code","description","category","severity","disposition"]),"inspection-templates":(InspectionTemplate,["factory_id","name","checks"])}
    if entity not in configs: abort(404)
    model,fields=configs[entity]
    edit_id=request.args.get("edit") or request.form.get("edit_id")
    editing=db.session.get(model,edit_id) if edit_id else None
    if edit_id and not editing: abort(404)
    if request.method=="POST":
        values={f:request.form.get(f,"").strip() or None for f in fields}
        if model is Process and not values.get("form_schema"): values["form_schema"]="[]"
        if model is InspectionTemplate and not values.get("checks"): values["checks"]="[]"
        if model is Process and values.get("form_schema"):
            try:
                import json
                schema=json.loads(values["form_schema"])
                if not isinstance(schema,list) or any(not isinstance(item,dict) or "name" not in item for item in schema): raise ValueError
            except (ValueError,TypeError):
                flash('Process form schema must be a JSON list, e.g. [{"name":"temperature","label":"Observed temperature","type":"number","required":true}].',"danger")
                return redirect(url_for("admin.master",entity=entity))
        required=[f for f in fields if f in {"code","name","factory_id","employee_code","item_type","uom","start_time","end_time","description","category","severity","disposition"}]
        missing=[f for f in required if not values.get(f)]
        if missing: flash("Required fields: "+", ".join(missing),"danger")
        else:
            row=editing or model(**values)
            if editing:
                for key,value in values.items(): setattr(row,key,value)
            else: db.session.add(row)
            record("UPDATE" if editing else "CREATE",model.__name__,row.id,values); db.session.commit(); flash("Record updated." if editing else "Record created.","success"); return redirect(url_for("admin.master",entity=entity))
    rows=db.session.execute(select(model).order_by(model.created_at.desc())).scalars().all()
    return render_template("administration/master.html",entity=entity.replace("-"," ").title(),slug=entity,fields=fields,rows=rows,editing=editing)

@bp.post("/master/<entity>/<row_id>/delete")
@permission_required("master.manage")
def delete_master(entity,row_id):
    configs={"companies":Company,"factories":Factory,"departments":Department,"employees":Employee,"categories":ItemCategory,"items":Item,"processes":Process,"lines":ProductionLine,"shifts":Shift,"equipment":Equipment,"defects":Defect,"inspection-templates":InspectionTemplate}
    model=configs.get(entity)
    if not model: abort(404)
    row=db.get_or_404(model,row_id)
    record("DELETE",model.__name__,row.id,{})
    try:
        db.session.delete(row); db.session.commit(); flash("Record permanently deleted.","success")
    except Exception:
        db.session.rollback(); flash("This record is still referenced by other records and cannot be deleted yet.","danger")
    return redirect(url_for("admin.master",entity=entity))

@bp.route("/routes",methods=["GET","POST"])
@permission_required("master.manage")
def routes():
    editing=db.session.get(ManufacturingRoute,request.args.get("edit")) if request.args.get("edit") else None
    if request.method=="POST":
        route=editing or ManufacturingRoute(factory_id=request.form["factory_id"],product_id=request.form["product_id"],code=request.form["code"].strip(),name=request.form["name"].strip(),revision=request.form.get("revision","A"),approved=False)
        steps=[x for x in request.form.getlist("process_ids") if x]
        if not steps: flash("Add at least one process step.","danger")
        else:
            route.factory_id=request.form["factory_id"]; route.product_id=request.form["product_id"]; route.code=request.form["code"].strip(); route.name=request.form["name"].strip(); route.revision=request.form.get("revision","A"); route.approved=False
            route.steps=[RouteStep(process_id=pid,sequence=i) for i,pid in enumerate(steps)]; db.session.add(route); record("UPDATE" if editing else "CREATE","ManufacturingRoute",route.id,{"code":route.code,"steps":len(steps)},route.factory_id); db.session.commit(); flash("Route saved as unapproved; engineering approval is required before release.","success")
            return redirect(url_for("admin.routes"))
    return render_template("administration/routes.html",routes=ManufacturingRoute.query.order_by(ManufacturingRoute.code).all(),factories=Factory.query.filter_by(active=True).all(),products=Item.query.filter_by(active=True,item_type="FG").all(),processes=Process.query.filter_by(active=True).all(),editing=editing)

@bp.post("/routes/<route_id>/delete")
@permission_required("master.manage")
def delete_route(route_id):
    route=db.get_or_404(ManufacturingRoute,route_id)
    from ..models import JobOrder
    if JobOrder.query.filter_by(route_id=route.id).first(): flash("A route assigned to a job order cannot be deleted until those job orders are removed.","danger")
    else:
        record("DELETE","ManufacturingRoute",route.id,{},route.factory_id); db.session.delete(route); db.session.commit(); flash("Route permanently deleted.","success")
    return redirect(url_for("admin.routes"))

@bp.post("/routes/<route_id>/approve")
@permission_required("master.manage")
def approve_route(route_id):
    route=db.get_or_404(ManufacturingRoute,route_id)
    if not route.steps: flash("A route needs at least one process step before approval.","danger")
    else:
        route.approved=True
        record("APPROVE","ManufacturingRoute",route.id,{"revision":route.revision},route.factory_id)
        db.session.commit(); flash("Route approved and available for job planning.","success")
    return redirect(url_for("admin.routes"))
