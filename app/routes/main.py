from datetime import datetime, time, timedelta, timezone
from flask import Blueprint, render_template
from flask_login import login_required, current_user
from sqlalchemy import func
from ..extensions import db
from ..models import JobOrder, Lot, Operation

bp = Blueprint("main", __name__)


@bp.get("/")
@bp.get("/dashboard")
@login_required
def dashboard():
    today = datetime.now(timezone.utc).date()
    start=datetime.combine(today,time.min,tzinfo=timezone.utc); end=start+timedelta(days=1)
    operations=db.select(Operation).join(Lot,Operation.lot_id==Lot.id).where(Operation.created_at>=start,Operation.created_at<end)
    jobs=db.select(JobOrder).where(JobOrder.status.in_(["Released", "In Progress"]))
    lots=db.select(Lot).where(Lot.status.in_(["Released", "In Progress", "Rework", "Hold"]))
    if not current_user.has_permission("*"):
        factory_ids=[f.id for f in current_user.factories]
        operations=operations.where(Lot.factory_id.in_(factory_ids)); jobs=jobs.where(JobOrder.factory_id.in_(factory_ids)); lots=lots.where(Lot.factory_id.in_(factory_ids))
    produced = db.session.scalar(operations.with_only_columns(func.coalesce(func.sum(Operation.good_qty), 0))) or 0
    rejected = db.session.scalar(operations.with_only_columns(func.coalesce(func.sum(Operation.rejected_qty), 0))) or 0
    open_jobs = db.session.scalar(jobs.with_only_columns(func.count(JobOrder.id))) or 0
    wip = db.session.scalar(lots.with_only_columns(func.coalesce(func.sum(Lot.quantity), 0))) or 0
    return render_template("dashboard/index.html", produced=produced, rejected=rejected, open_jobs=open_jobs, wip=wip)
