from datetime import datetime, timezone
from uuid import uuid4
from flask_login import UserMixin
from sqlalchemy import CheckConstraint, UniqueConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy import String, Text, Boolean, DateTime, Integer, Float, ForeignKey
from ..extensions import db, login_manager


def uid(): return str(uuid4())
def utcnow(): return datetime.now(timezone.utc)


class Base(db.Model):
    __abstract__ = True
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    created_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    updated_by: Mapped[str | None] = mapped_column(String(36), ForeignKey("users.id"), nullable=True)
    active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    def __init__(self, **kwargs):
        kwargs.setdefault("id", uid())
        super().__init__(**kwargs)


class Company(Base):
    __tablename__ = "companies"
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    address: Mapped[str | None] = mapped_column(Text)
    contact: Mapped[str | None] = mapped_column(String(120))


class Factory(Base):
    __tablename__ = "factories"
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    company_id: Mapped[str] = mapped_column(ForeignKey("companies.id"), nullable=False)
    address: Mapped[str | None] = mapped_column(Text)
    location: Mapped[str | None] = mapped_column(String(120))
    timezone: Mapped[str] = mapped_column(String(60), default="UTC", nullable=False)


class Department(Base):
    __tablename__ = "departments"
    __table_args__ = (UniqueConstraint("factory_id", "code"),)
    factory_id: Mapped[str] = mapped_column(ForeignKey("factories.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("departments.id"))


class Employee(Base):
    __tablename__ = "employees"
    __table_args__ = (UniqueConstraint("factory_id", "employee_code"),)
    factory_id: Mapped[str] = mapped_column(ForeignKey("factories.id"), nullable=False)
    department_id: Mapped[str | None] = mapped_column(ForeignKey("departments.id"))
    employee_code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    designation: Mapped[str | None] = mapped_column(String(120))
    contact: Mapped[str | None] = mapped_column(String(120))


class Role(Base):
    __tablename__ = "roles"
    name: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    permissions: Mapped[list["Permission"]] = relationship(secondary="role_permissions", back_populates="roles")


class Permission(Base):
    __tablename__ = "permissions"
    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    roles: Mapped[list[Role]] = relationship(secondary="role_permissions", back_populates="permissions")


class RolePermission(db.Model):
    __tablename__ = "role_permissions"
    role_id: Mapped[str] = mapped_column(ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True)
    permission_id: Mapped[str] = mapped_column(ForeignKey("permissions.id", ondelete="CASCADE"), primary_key=True)


class User(Base, UserMixin):
    __tablename__ = "users"
    username: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(160), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(256), nullable=False)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    employee_id: Mapped[str | None] = mapped_column(ForeignKey("employees.id"))
    roles: Mapped[list[Role]] = relationship(secondary="user_roles", back_populates="users")
    factories: Mapped[list[Factory]] = relationship(secondary="user_factories")

    def has_permission(self, code):
        return any(p.code == "*" or p.code == code for role in self.roles for p in role.permissions)

    @property
    def is_active(self):
        return self.active

    @property
    def display_name(self):
        return self.username


class UserRole(db.Model):
    __tablename__ = "user_roles"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    role_id: Mapped[str] = mapped_column(ForeignKey("roles.id", ondelete="CASCADE"), primary_key=True)


class UserFactory(db.Model):
    __tablename__ = "user_factories"
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), primary_key=True)
    factory_id: Mapped[str] = mapped_column(ForeignKey("factories.id", ondelete="CASCADE"), primary_key=True)

Role.users = relationship(User, secondary="user_roles", back_populates="roles")


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (Index("ix_audit_entity", "entity_type", "entity_id"),)
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    factory_id: Mapped[str | None] = mapped_column(ForeignKey("factories.id"))
    action: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(80), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(36))
    details: Mapped[str | None] = mapped_column(Text)


class ItemCategory(Base):
    __tablename__ = "item_categories"
    code: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)


class ItemSubcategory(Base):
    __tablename__ = "item_subcategories"
    category_id: Mapped[str] = mapped_column(ForeignKey("item_categories.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)


class Item(Base):
    __tablename__ = "items"
    code: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    category_id: Mapped[str | None] = mapped_column(ForeignKey("item_categories.id"))
    subcategory_id: Mapped[str | None] = mapped_column(ForeignKey("item_subcategories.id"))
    uom: Mapped[str] = mapped_column(String(20), default="EA", nullable=False)
    description: Mapped[str | None] = mapped_column(Text)
    item_type: Mapped[str] = mapped_column(String(30), default="COMPONENT", nullable=False)


class Process(Base):
    __tablename__ = "processes"
    factory_id: Mapped[str] = mapped_column(ForeignKey("factories.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    category: Mapped[str] = mapped_column(String(60), default="Manufacturing", nullable=False)
    form_schema: Mapped[str] = mapped_column(Text, default="[]", nullable=False)


class ProductionLine(Base):
    __tablename__ = "production_lines"
    factory_id: Mapped[str] = mapped_column(ForeignKey("factories.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name: Mapped[str] = mapped_column(String(100), nullable=False)


class Shift(Base):
    __tablename__ = "shifts"
    factory_id: Mapped[str] = mapped_column(ForeignKey("factories.id"), nullable=False)
    name: Mapped[str] = mapped_column(String(60), nullable=False)
    start_time: Mapped[str] = mapped_column(String(5), nullable=False)
    end_time: Mapped[str] = mapped_column(String(5), nullable=False)


class Equipment(Base):
    __tablename__ = "equipment"
    factory_id: Mapped[str] = mapped_column(ForeignKey("factories.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    process_id: Mapped[str | None] = mapped_column(ForeignKey("processes.id"))
    line_id: Mapped[str | None] = mapped_column(ForeignKey("production_lines.id"))
    manufacturer: Mapped[str | None] = mapped_column(String(120))
    model: Mapped[str | None] = mapped_column(String(120))


class ManufacturingRoute(Base):
    __tablename__ = "manufacturing_routes"
    factory_id: Mapped[str] = mapped_column(ForeignKey("factories.id"), nullable=False)
    product_id: Mapped[str] = mapped_column(ForeignKey("items.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    revision: Mapped[str] = mapped_column(String(20), default="A", nullable=False)
    approved: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    steps: Mapped[list["RouteStep"]] = relationship(order_by="RouteStep.sequence", cascade="all, delete-orphan")


class RouteStep(Base):
    __tablename__ = "route_steps"
    route_id: Mapped[str] = mapped_column(ForeignKey("manufacturing_routes.id", ondelete="CASCADE"), nullable=False)
    process_id: Mapped[str] = mapped_column(ForeignKey("processes.id"), nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, nullable=False)
    process: Mapped[Process] = relationship()


class BOM(Base):
    __tablename__ = "boms"
    product_id: Mapped[str] = mapped_column(ForeignKey("items.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    revision: Mapped[str] = mapped_column(String(20), default="A", nullable=False)
    effective_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BOMLine(Base):
    __tablename__ = "bom_lines"
    bom_id: Mapped[str] = mapped_column(ForeignKey("boms.id", ondelete="CASCADE"), nullable=False)
    item_id: Mapped[str] = mapped_column(ForeignKey("items.id"), nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    uom: Mapped[str] = mapped_column(String(20), nullable=False)


class ProductSpec(Base):
    __tablename__ = "product_specs"
    product_id: Mapped[str] = mapped_column(ForeignKey("items.id"), nullable=False)
    revision: Mapped[str] = mapped_column(String(20), nullable=False)
    specifications: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    demonstration: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Defect(Base):
    __tablename__ = "defects"
    factory_id: Mapped[str] = mapped_column(ForeignKey("factories.id"), nullable=False)
    code: Mapped[str] = mapped_column(String(50), nullable=False)
    description: Mapped[str] = mapped_column(String(200), nullable=False)
    category: Mapped[str] = mapped_column(String(80), nullable=False)
    severity: Mapped[str] = mapped_column(String(30), nullable=False)
    disposition: Mapped[str] = mapped_column(String(40), default="Review", nullable=False)


class JobOrder(Base):
    __tablename__ = "job_orders"
    __table_args__ = (CheckConstraint("planned_quantity > 0"),)
    factory_id: Mapped[str] = mapped_column(ForeignKey("factories.id"), nullable=False)
    product_id: Mapped[str] = mapped_column(ForeignKey("items.id"), nullable=False)
    route_id: Mapped[str] = mapped_column(ForeignKey("manufacturing_routes.id"), nullable=False)
    line_id: Mapped[str | None] = mapped_column(ForeignKey("production_lines.id"))
    number: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    planned_quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="Released", nullable=False)
    planned_start: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    planned_end: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    order_type: Mapped[str | None] = mapped_column(String(80))
    item: Mapped[str | None] = mapped_column(String(160))
    product_spec: Mapped[str | None] = mapped_column(Text)
    priority: Mapped[str | None] = mapped_column(String(30))
    module_type: Mapped[str | None] = mapped_column(String(100))
    module_wattage: Mapped[float | None] = mapped_column(Float)
    module_country: Mapped[str | None] = mapped_column(String(80))
    module_bus_bar: Mapped[str | None] = mapped_column(String(40))
    module_description: Mapped[str | None] = mapped_column(Text)
    route: Mapped[ManufacturingRoute] = relationship()
    lots: Mapped[list["Lot"]] = relationship(back_populates="job_order")
    cell_batches: Mapped[list["JobOrderCellBatch"]] = relationship(cascade="all, delete-orphan", order_by="JobOrderCellBatch.id")


class JobOrderCellBatch(Base):
    __tablename__ = "job_order_cell_batches"
    job_order_id: Mapped[str] = mapped_column(ForeignKey("job_orders.id", ondelete="CASCADE"), nullable=False)
    batch_number: Mapped[str] = mapped_column(String(100), nullable=False)
    part_number: Mapped[str | None] = mapped_column(String(80))
    quantity: Mapped[int | None] = mapped_column(Integer)
    wattage: Mapped[float | None] = mapped_column(Float)
    efficiency: Mapped[float | None] = mapped_column(Float)
    technology: Mapped[str | None] = mapped_column(String(80))
    country: Mapped[str | None] = mapped_column(String(80))
    grade: Mapped[str | None] = mapped_column(String(40))
    description: Mapped[str | None] = mapped_column(Text)


class Lot(Base):
    __tablename__ = "lots"
    __table_args__ = (CheckConstraint("quantity > 0"),)
    factory_id: Mapped[str] = mapped_column(ForeignKey("factories.id"), nullable=False)
    job_order_id: Mapped[str] = mapped_column(ForeignKey("job_orders.id"), nullable=False)
    number: Mapped[str] = mapped_column(String(60), unique=True, nullable=False)
    item: Mapped[str | None] = mapped_column(String(160))
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    planned_completion: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    current_step: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="Released", nullable=False)
    job_order: Mapped[JobOrder] = relationship(back_populates="lots")
    operations: Mapped[list["Operation"]] = relationship(back_populates="lot")


class LotMovement(Base):
    __tablename__ = "lot_movements"
    lot_id: Mapped[str] = mapped_column(ForeignKey("lots.id"), nullable=False)
    from_step: Mapped[int] = mapped_column(Integer, nullable=False)
    to_step: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str] = mapped_column(String(240), nullable=False)
    operator_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))


class Operation(Base):
    __tablename__ = "operations"
    __table_args__ = (CheckConstraint("input_qty = good_qty + rejected_qty + rework_qty"), CheckConstraint("input_qty > 0"))
    lot_id: Mapped[str] = mapped_column(ForeignKey("lots.id"), nullable=False)
    process_id: Mapped[str] = mapped_column(ForeignKey("processes.id"), nullable=False)
    equipment_id: Mapped[str | None] = mapped_column(ForeignKey("equipment.id"))
    operator_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    input_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    good_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    rejected_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    rework_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    parameters: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    remarks: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30), default="Completed", nullable=False)
    lot: Mapped[Lot] = relationship(back_populates="operations")
    process: Mapped[Process] = relationship()
    equipment: Mapped[Equipment | None] = relationship()


class InspectionTemplate(Base):
    __tablename__ = "inspection_templates"
    factory_id: Mapped[str] = mapped_column(ForeignKey("factories.id"), nullable=False)
    process_id: Mapped[str | None] = mapped_column(ForeignKey("processes.id"))
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    checks: Mapped[str] = mapped_column(Text, default="[]", nullable=False)
    demonstration: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class InspectionResult(Base):
    __tablename__ = "inspection_results"
    lot_id: Mapped[str] = mapped_column(ForeignKey("lots.id"), nullable=False)
    template_id: Mapped[str | None] = mapped_column(ForeignKey("inspection_templates.id"))
    inspector_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    result: Mapped[str] = mapped_column(String(30), nullable=False)
    details: Mapped[str] = mapped_column(Text, default="{}", nullable=False)
    remarks: Mapped[str | None] = mapped_column(Text)


class Nonconformance(Base):
    __tablename__ = "nonconformances"
    nc_number: Mapped[str | None] = mapped_column(String(60), unique=True)
    lot_id: Mapped[str] = mapped_column(ForeignKey("lots.id"), nullable=False)
    defect_id: Mapped[str] = mapped_column(ForeignKey("defects.id"), nullable=False)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    grade: Mapped[str | None] = mapped_column(String(40))
    location: Mapped[str | None] = mapped_column(String(120))
    line: Mapped[str | None] = mapped_column(String(80))
    remarks: Mapped[str | None] = mapped_column(Text)
    disposition: Mapped[str] = mapped_column(String(40), default="Hold", nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="Open", nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    lot: Mapped[Lot] = relationship()


class ReworkTransaction(Base):
    __tablename__ = "rework_transactions"
    lot_id: Mapped[str] = mapped_column(ForeignKey("lots.id"), nullable=False)
    nonconformance_id: Mapped[str | None] = mapped_column(ForeignKey("nonconformances.id"))
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)


class MaterialBatch(Base):
    __tablename__ = "material_batches"
    item_id: Mapped[str] = mapped_column(ForeignKey("items.id"), nullable=False)
    factory_id: Mapped[str] = mapped_column(ForeignKey("factories.id"), nullable=False)
    batch_number: Mapped[str] = mapped_column(String(80), nullable=False)
    supplier: Mapped[str | None] = mapped_column(String(120))
    consumptions: Mapped[list["MaterialConsumption"]] = relationship(back_populates="batch")


class MaterialConsumption(Base):
    __tablename__ = "material_consumptions"
    lot_id: Mapped[str] = mapped_column(ForeignKey("lots.id"), nullable=False)
    batch_id: Mapped[str] = mapped_column(ForeignKey("material_batches.id"), nullable=False)
    quantity: Mapped[float] = mapped_column(Float, nullable=False)
    batch: Mapped[MaterialBatch] = relationship(back_populates="consumptions")


class ModuleSerial(Base):
    __tablename__ = "module_serials"
    serial_number: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    lot_id: Mapped[str] = mapped_column(ForeignKey("lots.id"), nullable=False)
    job_order_id: Mapped[str] = mapped_column(ForeignKey("job_orders.id"), nullable=False)
    status: Mapped[str] = mapped_column(String(30), default="WIP", nullable=False)
    lot: Mapped[Lot] = relationship()
    job_order: Mapped[JobOrder] = relationship()


class CellIdentity(Base):
    __tablename__ = "cell_identities"
    cell_id: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    batch_id: Mapped[str | None] = mapped_column(ForeignKey("material_batches.id"))
    lot_id: Mapped[str] = mapped_column(ForeignKey("lots.id"), nullable=False)
    module_serial_id: Mapped[str | None] = mapped_column(ForeignKey("module_serials.id"))
    cell_type: Mapped[str | None] = mapped_column(String(80))
    tabber: Mapped[str | None] = mapped_column(String(80))
    quantity: Mapped[int | None] = mapped_column(Integer)
    efficiency: Mapped[float | None] = mapped_column(Float)
    technology: Mapped[str | None] = mapped_column(String(80))
    country: Mapped[str | None] = mapped_column(String(80))
    grade: Mapped[str | None] = mapped_column(String(40))
    description: Mapped[str | None] = mapped_column(Text)
    operator_layup_1: Mapped[str | None] = mapped_column(String(120))
    operator_layup_2: Mapped[str | None] = mapped_column(String(120))
    operator_stringing_1: Mapped[str | None] = mapped_column(String(120))
    operator_stringing_2: Mapped[str | None] = mapped_column(String(120))


class GenealogyLink(Base):
    __tablename__ = "genealogy_links"
    serial_id: Mapped[str] = mapped_column(ForeignKey("module_serials.id"), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(36), nullable=False)
    detail: Mapped[str | None] = mapped_column(Text)


@login_manager.user_loader
def load_user(user_id):
    return db.session.get(User, user_id)
