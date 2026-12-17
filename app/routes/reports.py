import csv
from io import StringIO
from flask import Blueprint, Response, render_template
from flask_login import current_user
from sqlalchemy import select
from ..extensions import db
from ..models import Operation
from ..security.access import permission_required

bp=Blueprint("reports",__name__,url_prefix="/reports")

@bp.get("/")
@permission_required("reports.view")
def index():
    operations=db.session.execute(select(Operation).order_by(Operation.created_at.desc()).limit(500)).scalars().all()
    if not current_user.has_permission("*"):
        allowed={f.id for f in current_user.factories}; operations=[o for o in operations if o.lot.factory_id in allowed]
    return render_template("reports/index.html",operations=operations)

@bp.get("/production.csv")
@permission_required("reports.view")
def csv_export():
    rows=db.session.execute(select(Operation).order_by(Operation.created_at)).scalars().all()
    if not current_user.has_permission("*"):
        allowed={f.id for f in current_user.factories}; rows=[o for o in rows if o.lot.factory_id in allowed]
    buf=StringIO(); writer=csv.writer(buf); writer.writerow(["Created UTC","Lot","Process","Input","Good","Rejected","Rework"])
    for o in rows: writer.writerow([o.created_at.isoformat(),o.lot.number,o.process.name,o.input_qty,o.good_qty,o.rejected_qty,o.rework_qty])
    return Response(buf.getvalue(),mimetype="text/csv",headers={"Content-Disposition":"attachment; filename=solarmes-production.csv"})
