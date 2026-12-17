from werkzeug.security import generate_password_hash, check_password_hash
import re
from app.extensions import db
from app.models import (
    Company,
    Factory,
    Role,
    Permission,
    User,
    Item,
    Process,
    ManufacturingRoute,
    RouteStep,
    JobOrder,
    Lot,
    Operation,
    AuditLog,
    ModuleSerial,
    InspectionResult,
    Defect,
    Nonconformance,
    CellIdentity,
)
from app.services.workflows import complete_operation, move_lot, WorkflowError


def setup_data():
    company = Company(code="T", name="Test Co")
    db.session.add(company)
    db.session.flush()
    factory = Factory(code="F", name="Test Factory", company_id=company.id)
    db.session.add(factory)
    db.session.flush()
    perm = Permission(code="*", description="all")
    role = Role(name="Admin", permissions=[perm])
    user = User(
        username="tester",
        email="test@example.test",
        password_hash=generate_password_hash("correct horse battery staple"),
        roles=[role],
        factories=[factory],
    )
    db.session.add(user)
    product = Item(code="P", name="Product", item_type="FG")
    p1 = Process(factory_id=factory.id, code="P1", name="Step 1")
    p2 = Process(factory_id=factory.id, code="P2", name="Step 2")
    db.session.add_all([product, p1, p2])
    db.session.flush()
    route = ManufacturingRoute(
        factory_id=factory.id,
        product_id=product.id,
        code="R",
        name="Route",
        approved=True,
        steps=[
            RouteStep(process_id=p1.id, sequence=0),
            RouteStep(process_id=p2.id, sequence=1),
        ],
    )
    db.session.add(route)
    db.session.flush()
    job = JobOrder(
        factory_id=factory.id,
        product_id=product.id,
        route_id=route.id,
        number="J1",
        planned_quantity=10,
    )
    db.session.add(job)
    db.session.flush()
    lot = Lot(factory_id=factory.id, job_order_id=job.id, number="L1", quantity=10)
    db.session.add(lot)
    db.session.commit()
    return user, factory, route, lot


def test_password_hash_is_not_plaintext(app):
    with app.app_context():
        user, *_ = setup_data()
        assert user.password_hash != "correct horse battery staple"
        assert check_password_hash(user.password_hash, "correct horse battery staple")


def test_login_and_logout(app, client):
    with app.app_context():
        setup_data()
    response = client.post(
        "/auth/login",
        data={"username": "tester", "password": "correct horse battery staple"},
        follow_redirects=True,
    )
    assert response.status_code == 200 and b"Production overview" in response.data
    response = client.post("/auth/logout", follow_redirects=True)
    assert b"Sign in" in response.data


def test_login_form_submits_csrf_field(app, client):
    app.config["WTF_CSRF_ENABLED"] = True
    with app.app_context():
        setup_data()
    page = client.get("/auth/login")
    match = re.search(rb'name="csrf_token" value="([^"]+)"', page.data)
    assert match, "login page must render a CSRF form field"
    response = client.post(
        "/auth/login",
        data={
            "username": "tester",
            "password": "correct horse battery staple",
            "csrf_token": match.group(1).decode(),
        },
        follow_redirects=True,
    )
    assert response.status_code == 200 and b"Production overview" in response.data


def test_repeated_login_failures_lock_account(app, client):
    with app.app_context():
        setup_data()
    for _ in range(5):
        client.post("/auth/login", data={"username": "tester", "password": "wrong"})
    response = client.post(
        "/auth/login",
        data={"username": "tester", "password": "correct horse battery staple"},
    )
    assert b"temporarily locked" in response.data


def test_permission_denies_unassigned_user(app, client):
    with app.app_context():
        company = Company(code="T", name="Test")
        db.session.add(company)
        db.session.flush()
        factory = Factory(code="F", name="F", company_id=company.id)
        db.session.add(factory)
        db.session.flush()
        role = Role(name="No access")
        user = User(
            username="limited",
            email="limited@example.test",
            password_hash=generate_password_hash("long password for test"),
            roles=[role],
            factories=[factory],
        )
        db.session.add(user)
        db.session.commit()
    client.post(
        "/auth/login",
        data={"username": "limited", "password": "long password for test"},
    )
    assert client.get("/production/console").status_code == 403


def test_operation_quantity_validation_and_route_movement(app):
    with app.app_context():
        user, factory, route, lot = setup_data()
        try:
            complete_operation(lot.id, 10, 8, 1, 0, user)
            assert False, "bad reconciliation should fail"
        except WorkflowError:
            pass
        op = complete_operation(lot.id, 10, 9, 1, 0, user)
        assert op.input_qty == 10 and lot.quantity == 9
        try:
            move_lot(lot.id, 0, 9, "advance", user)
            assert False, "cannot skip current route step"
        except WorkflowError:
            pass
        move_lot(lot.id, 1, 9, "complete step one", user)
        assert lot.current_step == 1
        db.session.commit()
        assert Operation.query.count() == 1
        assert AuditLog.query.filter_by(action="COMPLETE").count() == 1


def test_operation_completion_advances_and_rejects_completion_after_route(app):
    with app.app_context():
        user, _, _, lot = setup_data()
        complete_operation(lot.id, 10, 10, 0, 0, user)
        assert lot.current_step == 1
        complete_operation(lot.id, 10, 10, 0, 0, user)
        assert lot.status == "Completed"
        try:
            complete_operation(lot.id, 10, 10, 0, 0, user)
            assert False, "completion after the final route step should fail"
        except WorkflowError:
            pass


def test_completed_route_creates_searchable_serial_genealogy(app, client):
    with app.app_context():
        user, _, _, lot = setup_data()
        complete_operation(lot.id, 10, 10, 0, 0, user)
        complete_operation(lot.id, 10, 10, 0, 0, user)
        db.session.commit()
        serial = ModuleSerial.query.filter_by(lot_id=lot.id).first()
        assert ModuleSerial.query.filter_by(lot_id=lot.id).count() == 10
        serial_number = serial.serial_number
        serial_id = serial.id
    client.post(
        "/auth/login",
        data={"username": "tester", "password": "correct horse battery staple"},
    )
    response = client.get(f"/traceability/serial/{serial_id}")
    assert response.status_code == 200 and serial_number.encode() in response.data


def test_shop_floor_console_advances_to_the_next_process_after_completion(app, client):
    with app.app_context():
        user, _, _, lot = setup_data()
        complete_operation(lot.id, 10, 10, 0, 0, user)
        db.session.commit()
        lot_id = lot.id
    client.post(
        "/auth/login",
        data={"username": "tester", "password": "correct horse battery staple"},
    )
    page = client.get("/production/console")
    assert (
        page.status_code == 200
        and b"Step 2 of 2" in page.data
        and b"Complete operation" in page.data
    )
    completed = client.post(
        f"/production/lots/{lot_id}/complete",
        data={
            "input_qty": "10",
            "good_qty": "10",
            "rejected_qty": "0",
            "rework_qty": "0",
        },
        follow_redirects=True,
    )
    assert completed.status_code == 200
    with app.app_context():
        assert db.session.get(Lot, lot_id).status == "Completed"


def test_job_order_release_creates_one_full_quantity_auto_numbered_lot(app, client):
    with app.app_context():
        _, factory, route, _ = setup_data()
        product = route.product_id
        factory_id = factory.id
        route_id = route.id
    client.post(
        "/auth/login",
        data={"username": "tester", "password": "correct horse battery staple"},
    )
    response = client.post(
        "/production/jobs",
        data={
            "number": "J-RELEASE",
            "factory_id": factory_id,
            "route_id": route_id,
            "product_id": product,
            "planned_quantity": "37",
            "status": "Released",
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    with app.app_context():
        lot = Lot.query.filter_by(
            job_order_id=JobOrder.query.filter_by(number="J-RELEASE").one().id
        ).one()
        assert lot.quantity == 37 and re.fullmatch(r"[0-9A-Z]{7}", lot.number)


def test_shopfloor_landing_renders_requested_menu_and_summary(app, client):
    with app.app_context():
        setup_data()
    client.post(
        "/auth/login",
        data={"username": "tester", "password": "correct horse battery staple"},
    )
    response = client.get("/production/shopfloor")
    assert (
        response.status_code == 200
        and b"QC Inspection FG" in response.data
        and b"Station Plan Vs. Actual" in response.data
        and b"No Data Available" in response.data
    )


def test_qc_scan_submit_saves_finished_good_details(app, client):
    with app.app_context():
        _, _, _, lot = setup_data()
        serial = ModuleSerial(
            serial_number="FG-SERIAL-001", lot_id=lot.id, job_order_id=lot.job_order_id
        )
        db.session.add(serial)
        db.session.commit()
        lot_id = lot.id
    client.post(
        "/auth/login",
        data={"username": "tester", "password": "correct horse battery staple"},
    )
    page = client.get("/quality/?serial=FG-SERIAL-001")
    assert (
        page.status_code == 200
        and b"Serial Number Scan" in page.data
        and b"Move to NCM" in page.data
    )
    saved = client.post(
        "/quality/inspect",
        data={
            "action": "submit",
            "lot_id": lot_id,
            "serial_number": "FG-SERIAL-001",
            "result": "Pass",
            "grade": "A",
            "new_fg_part_number": "FG-NEW-01",
            "remarks": "QC passed",
        },
        follow_redirects=True,
    )
    assert saved.status_code == 200
    with app.app_context():
        result = InspectionResult.query.one()
        assert (
            '"grade": "A"' in result.details
            and '"new_fg_part_number": "FG-NEW-01"' in result.details
        )


def test_qc_move_to_ncm_persists_defect_details(app, client):
    with app.app_context():
        _, factory, _, lot = setup_data()
        defect = Defect(
            factory_id=factory.id,
            code="D01",
            description="Frame scratch",
            category="Appearance",
            severity="Minor",
        )
        db.session.add(defect)
        db.session.commit()
        lot_id = lot.id
        defect_id = defect.id
    client.post(
        "/auth/login",
        data={"username": "tester", "password": "correct horse battery staple"},
    )
    response = client.post(
        "/quality/inspect",
        data={
            "action": "move_ncm",
            "lot_id": lot_id,
            "defect_id[]": [defect_id],
            "defect_grade[]": ["B"],
            "defect_location[]": ["Upper left"],
            "defect_line[]": ["Line 2"],
            "defect_remarks[]": ["Visible mark"],
            "defect_quantity[]": ["1"],
        },
        follow_redirects=True,
    )
    assert response.status_code == 200
    with app.app_context():
        row = Nonconformance.query.one()
        assert (
            row.nc_number.startswith("NC")
            and row.grade == "B"
            and row.location == "Upper left"
            and row.line == "Line 2"
            and row.remarks == "Visible mark"
        )


def test_wip_trace_page_and_submit_save_stage_and_defects(app, client):
    with app.app_context():
        _, factory, _, lot = setup_data()
        defect = Defect(
            factory_id=factory.id,
            code="W01",
            description="Cell mark",
            category="Appearance",
            severity="Minor",
        )
        db.session.add(defect)
        db.session.commit()
        lot_id = lot.id
        defect_id = defect.id
    client.post(
        "/auth/login",
        data={"username": "tester", "password": "correct horse battery staple"},
    )
    page = client.get(f"/traceability/wip-trace?lot_id={lot_id}")
    assert (
        page.status_code == 200
        and b"Production Target" in page.data
        and b"Rework Moved Quantity" in page.data
        and b"Add Defects" in page.data
    )
    response = client.post(
        "/traceability/wip-trace/submit",
        data={
            "lot_id": lot_id,
            "defect_id[]": [defect_id],
            "defect_grade[]": ["B"],
            "defect_location[]": ["Cell 4"],
            "defect_line[]": ["Line 1"],
            "defect_remarks[]": ["Needs review"],
        },
        follow_redirects=True,
    )
    assert (
        response.status_code == 200
        and b"WIP trace submitted and defects sent to NCM" in response.data
    )
    with app.app_context():
        assert InspectionResult.query.one().result == "Pass"
        row = Nonconformance.query.one()
        assert (
            row.grade == "B"
            and row.location == "Cell 4"
            and row.line == "Line 1"
            and row.remarks == "Needs review"
        )


def test_cell_inspection_saves_cell_details(app, client):
    with app.app_context():
        _, _, _, lot = setup_data()
        job_id = lot.job_order_id
        lot_id = lot.id
    client.post(
        "/auth/login",
        data={"username": "tester", "password": "correct horse battery staple"},
    )
    page = client.get(f"/traceability/cell-inspection?job_id={job_id}&lot_id={lot_id}")
    assert (
        page.status_code == 200
        and b"Operator Layup 1" in page.data
        and b"Cell Efficiency" in page.data
    )
    saved = client.post(
        "/traceability/cell-inspection/submit",
        data={
            "lot_id": lot_id,
            "cell_id": "CELL-001",
            "cell_number": "CELL-001",
            "cell_type": "Mono",
            "tabber": "TB-1",
            "cell_quantity": "4",
            "cell_efficiency": "22.5",
            "technology": "TOPCon",
            "country": "India",
            "grade": "A",
            "description": "182 mm cell",
            "operator_layup_1": "OP-1",
        },
        follow_redirects=True,
    )
    assert saved.status_code == 200 and b"Cell inspection submitted" in saved.data
    with app.app_context():
        cell = CellIdentity.query.one()
        assert (
            cell.cell_id == "CELL-001"
            and cell.quantity == 4
            and cell.efficiency == 22.5
            and cell.technology == "TOPCon"
            and cell.operator_layup_1 == "OP-1"
        )


def test_authenticated_module_pages_render(app, client):
    with app.app_context():
        setup_data()
    client.post(
        "/auth/login",
        data={"username": "tester", "password": "correct horse battery staple"},
    )
    for path in [
        "/dashboard",
        "/admin/",
        "/admin/users",
        "/admin/roles",
        "/admin/master/companies",
        "/admin/routes",
        "/production/jobs",
        "/production/lots",
        "/production/console",
        "/production/shopfloor",
        "/quality/",
        "/reports/",
        "/traceability/",
        "/traceability/wip-trace",
        "/traceability/cell-inspection",
    ]:
        response = client.get(path)
        assert (
            response.status_code == 200
        ), f"{path} returned {response.status_code}: {response.data[:250]!r}"
