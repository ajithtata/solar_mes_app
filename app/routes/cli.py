import shutil
from getpass import getpass
from pathlib import Path
import click
from flask.cli import with_appcontext
from sqlalchemy import select
from werkzeug.security import generate_password_hash
from ..extensions import db
from ..models import Company, Factory, Department, Role, Permission, User, UserFactory, ItemCategory, Item, Process, ProductionLine, Shift, Equipment, ManufacturingRoute, RouteStep, BOM, BOMLine, ProductSpec, Defect, InspectionTemplate, JobOrder, Lot

PERMS={"admin.view":"View administration","users.manage":"Manage users","roles.manage":"Manage roles","master.manage":"Manage master data","production.view":"View production","production.manage":"Manage jobs and lots","production.execute":"Execute shop floor operations","quality.view":"View quality","quality.inspect":"Record inspections","quality.rework":"Manage rework","reports.view":"View reports","traceability.view":"Search traceability","traceability.manage":"Record traceability data"}

def register_cli(app):
    @app.cli.command("create-admin")
    @with_appcontext
    def create_admin():
        """Create the first administrator interactively."""
        if User.query.first(): click.echo("A user already exists. Use the user management screen."); return
        username=click.prompt("Administrator username").strip(); email=click.prompt("Administrator email").strip()
        password=getpass("Administrator password (8+ characters): "); confirm=getpass("Confirm password: ")
        if len(password)<8 or password!=confirm: raise click.ClickException("Password must be at least 8 characters and both entries must match.")
        role=Role.query.filter_by(name="Super Admin").first()
        if not role:
            role=Role(name="Super Admin",description="Full Tata Power Solar MES administration")
            role.permissions=Permission.query.all()
            if not role.permissions: role.permissions=[Permission(code="*",description="All permissions")]
            db.session.add(role)
        user=User(username=username,email=email,password_hash=generate_password_hash(password)); user.roles.append(role)
        factories=Factory.query.filter_by(active=True).all(); user.factories=factories
        db.session.add(user); db.session.commit(); click.echo("Administrator created.")

    @app.cli.command("seed-demo")
    @with_appcontext
    def seed_demo():
        """Create clearly marked demonstration records; never factory-approved parameters."""
        if Company.query.first(): click.echo("Database already contains company data; demo seed skipped."); return
        permissions=[Permission(code=k,description=v) for k,v in PERMS.items()]
        admin_role=Role(name="MES Admin",description="Demonstration administrator",permissions=permissions)
        operator_role=Role(name="Production Operator",description="Demonstration shop-floor user",permissions=[p for p in permissions if p.code in {"production.view","production.execute","quality.view"}])
        db.session.add_all([admin_role,operator_role])
        company=Company(code="DEMO",name="DEMO DATA — Solar Module Company",address="Demonstration address",contact="demo@example.invalid")
        db.session.add(company); db.session.flush()
        factory=Factory(code="DEMO-01",name="DEMO DATA — Factory 01",company_id=company.id,address="Demonstration address",location="Demo location",timezone="Asia/Kolkata")
        db.session.add(factory); db.session.flush()
        dept=Department(factory_id=factory.id,code="PROD",name="DEMO DATA — Production"); db.session.add(dept)
        category=ItemCategory(code="DEMO-COMP",name="DEMO DATA — Components"); db.session.add(category)
        product=Item(code="DEMO-FG-01",name="DEMO DATA — Solar Module",category_id=category.id,uom="EA",item_type="FG",description="Sample product; specifications require factory approval.")
        component=Item(code="DEMO-CELL",name="DEMO DATA — Solar Cell",category_id=category.id,uom="EA",item_type="COMPONENT"); db.session.add_all([product,component])
        line=ProductionLine(factory_id=factory.id,code="DEMO-L1",name="DEMO DATA — Line 1"); shift=Shift(factory_id=factory.id,name="DEMO DATA — Day shift",start_time="07:00",end_time="19:00")
        db.session.add_all([line,shift]); db.session.flush()
        process_names=["Cell Inspection","Cell Cutting","Cell Sorting / Inspection","Stringer","Layup","Pre-Lamination EL Inspection","Lamination","Framing","Junction Box","Post-Lamination EL Inspection","Final Testing","Quality FG Inspection","Packing / Finished Goods"]
        processes=[]
        for i,name in enumerate(process_names):
            p=Process(factory_id=factory.id,code=f"DEMO-P{i+1:02d}",name="DEMO DATA — "+name,category="Demonstration manufacturing",form_schema="[]"); processes.append(p)
        db.session.add_all(processes); db.session.flush()
        route=ManufacturingRoute(factory_id=factory.id,product_id=product.id,code="DEMO-ROUTE-01",name="DEMO DATA — Example route",revision="A",approved=True)
        route.steps=[RouteStep(process_id=p.id,sequence=i) for i,p in enumerate(processes)]; db.session.add(route)
        bom=BOM(product_id=product.id,code="DEMO-BOM-01",revision="A"); db.session.add(bom); db.session.flush(); db.session.add(BOMLine(bom_id=bom.id,item_id=component.id,quantity=1,uom="EA"))
        db.session.add(ProductSpec(product_id=product.id,revision="A",specifications='{"notice":"DEMONSTRATION ONLY; no approved acceptance limits supplied"}',demonstration=True))
        db.session.add(Equipment(factory_id=factory.id,code="DEMO-EQ-01",name="DEMO DATA — Example equipment",process_id=processes[0].id,line_id=line.id))
        defect=Defect(factory_id=factory.id,code="DEMO-DEF-01",description="DEMO DATA — Example visual defect",category="Demonstration",severity="Unrated",disposition="Review"); db.session.add(defect)
        db.session.add(InspectionTemplate(factory_id=factory.id,process_id=processes[0].id,name="DEMO DATA — Visual inspection (no acceptance limits)",checks='[{"field":"observations","type":"text","required":false}]',demonstration=True))
        job=JobOrder(factory_id=factory.id,product_id=product.id,route_id=route.id,line_id=line.id,number="DEMO-JO-001",planned_quantity=100,status="Released")
        db.session.add(job); db.session.flush(); db.session.add(Lot(factory_id=factory.id,job_order_id=job.id,number="DEMO-LOT-001",quantity=100))
        db.session.commit(); click.echo("Demonstration data created. No acceptance limits or process standards are represented.")

    @app.cli.command("backup-db")
    @click.option("--output", required=True)
    @with_appcontext
    def backup_db(output):
        uri=app.config["SQLALCHEMY_DATABASE_URI"]
        if not uri.startswith("sqlite:"): raise click.ClickException("This utility currently supports SQLite files only.")
        src=Path(uri.replace("sqlite:///","")); dest=Path(output); dest.parent.mkdir(parents=True,exist_ok=True); shutil.copy2(src,dest); click.echo(f"Backup written to {dest}")

    @app.cli.command("restore-db")
    @click.option("--source",required=True)
    @click.option("--confirm",is_flag=True)
    @with_appcontext
    def restore_db(source,confirm):
        if not confirm: raise click.ClickException("Pass --confirm after stopping the application and verifying the backup.")
        uri=app.config["SQLALCHEMY_DATABASE_URI"]
        if not uri.startswith("sqlite:"): raise click.ClickException("This utility currently supports SQLite files only.")
        src=Path(source)
        if not src.is_file(): raise click.ClickException("Backup file not found.")
        dest=Path(uri.replace("sqlite:///","")); shutil.copy2(src,dest); click.echo(f"Database restored from {src}")
