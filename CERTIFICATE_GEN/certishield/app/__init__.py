"""Flask application factory for CertiShield."""

from __future__ import annotations

import secrets
from datetime import timedelta
from functools import wraps

from flask import Flask, flash, g, jsonify, redirect, render_template, request, send_file, session, url_for
from flask_wtf.csrf import CSRFError, CSRFProtect, generate_csrf
from markupsafe import Markup

from app.config import Config
from app.repositories import Repository, issue_certificate, seed_bootstrap_admin, verify_certificate
from app.services import bulk_service
from app.services.crypto_service import DigitalSignature
from app.utils.helpers import Helpers, ValidationError
from app.utils.validators import validate_password

csrf = CSRFProtect()


def create_app(config: Config | None = None, *, initialize: bool = True) -> Flask:
    config = config or Config()
    app = Flask(__name__, template_folder="templates", static_folder="static")
    app.config["SECRET_KEY"] = config.SECRET_KEY
    app.config["SESSION_COOKIE_HTTPONLY"] = config.SESSION_COOKIE_HTTPONLY
    app.config["SESSION_COOKIE_SAMESITE"] = config.SESSION_COOKIE_SAMESITE
    app.config["SESSION_COOKIE_SECURE"] = config.SESSION_COOKIE_SECURE
    app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(seconds=config.PERMANENT_SESSION_LIFETIME)
    app.config["WTF_CSRF_ENABLED"] = config.WTF_CSRF_ENABLED
    app.config["WTF_CSRF_TIME_LIMIT"] = config.WTF_CSRF_TIME_LIMIT
    app.config["MAX_CONTENT_LENGTH"] = config.MAX_CONTENT_LENGTH
    app.config["SESSION_REFRESH_EACH_REQUEST"] = True

    config_obj = config
    csrf.init_app(app)

    repo = Repository(config_obj)
    if initialize:
        seed_bootstrap_admin(repo, config_obj)

    app.extensions["certishield_config"] = config_obj
    app.extensions["certishield_repo"] = repo

    # ------------------------------------------------------------------ helpers
    def _login_session(admin: dict) -> None:
        session.clear()
        session.permanent = True
        session["admin_id"] = admin["id"]
        session["csrf_token"] = secrets.token_hex(32)

    @app.template_global()
    def csrf_field() -> str:
        """Hidden CSRF input for plain HTML forms (Flask-WTF validates it)."""
        return Markup(f'<input type="hidden" name="csrf_token" value="{generate_csrf()}">')

    def current_admin() -> dict | None:
        admin_id = session.get("admin_id")
        if not admin_id:
            return None
        admin = repo.get_admin(int(admin_id))
        if admin and admin.get("is_active"):
            return admin
        session.clear()
        return None

    def login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.admin is None:
                flash("Please sign in to continue.", "warning")
                return redirect(url_for("login", next=request.path))
            return view(*args, **kwargs)

        return wrapped

    def api_login_required(view):
        @wraps(view)
        def wrapped(*args, **kwargs):
            if g.admin is None:
                return jsonify({"ok": False, "error": "Authentication required."}), 401
            return view(*args, **kwargs)

        return wrapped

    def wants_json() -> bool:
        return request.path.startswith("/api/") or request.headers.get("X-Requested-With") == "XMLHttpRequest"

    def _password_ok(password: str, password_hash: str) -> bool:
        if not password or not password_hash:
            return False
        return _verify_password(password, password_hash)

    _verify_password = DigitalSignature.verify_password
    _hash_password = DigitalSignature.hash_password

    @app.before_request
    def load_admin():
        g.admin = current_admin()

    @app.context_processor
    def inject_globals():
        return {
            "config": config_obj,
            "admin": g.get("admin"),
            "helpers": Helpers,
        }

    @app.errorhandler(CSRFError)
    def handle_csrf_error(error):
        if wants_json():
            return jsonify({"ok": False, "error": "Your session form token expired. Refresh and try again."}), 400
        flash("Your form session expired. Please try again.", "danger")
        return redirect(request.referrer or url_for("home")), 302

    @app.errorhandler(413)
    def handle_too_large(_error):
        if wants_json():
            return jsonify({"ok": False, "error": "File is too large. Maximum size is 25 MB."}), 413
        flash("The uploaded file is too large (maximum 25 MB).", "danger")
        return redirect(url_for("bulk_issue_page")), 302

    # -------------------------------------------------------------------- pages
    @app.get("/")
    def home():
        stats = repo.stats()
        return render_template("index.html", stats=stats)

    @app.route("/login", methods=["GET", "POST"])
    def login():
        next_url = request.args.get("next") or request.form.get("next") or ""
        if g.admin is not None and request.method == "GET":
            return redirect(url_for("dashboard"))
        if request.method == "POST":
            email = Helpers.clean_text(request.form.get("email")).lower()
            password = request.form.get("password") or ""
            admin = repo.get_admin_by_email(email) if email else None
            if admin and admin.get("is_active") and _password_ok(password, admin["password_hash"]):
                _login_session(admin)
                repo.log_event("admin_login", "success", admin_id=admin["id"], details={"email": email, "ip": request.remote_addr})
                flash(f"Welcome back, {admin['name']}.", "success")
                if next_url.startswith("/") and not next_url.startswith("//"):
                    return redirect(next_url)
                return redirect(url_for("dashboard"))
            repo.log_event("admin_login", "failed", details={"email": email, "ip": request.remote_addr})
            flash("Invalid email or password.", "danger")
            return render_template("login.html", email=email, next_url=next_url), 401
        return render_template("login.html", email="", next_url=next_url)

    @app.post("/logout")
    def logout():
        admin = g.admin
        if admin:
            repo.log_event("admin_logout", "success", admin_id=admin["id"])
        session.clear()
        flash("You have been signed out.", "info")
        return redirect(url_for("home"))

    @app.get("/dashboard")
    @login_required
    def dashboard():
        stats = repo.stats()
        return render_template("dashboard.html", stats=stats)

    @app.route("/certificates/new", methods=["GET", "POST"])
    @login_required
    def issue_page():
        if request.method == "POST":
            try:
                record = issue_certificate(repo, config_obj, request.form.to_dict(), admin_id=g.admin["id"])
                flash(f"Certificate {record['cert_id']} issued for {record['student_name']}.", "success")
                return redirect(url_for("certificate_detail", cert_id=record["cert_id"]))
            except ValidationError as exc:
                flash(str(exc), "danger")
                return render_template("issue.html", form=request.form, errors=[]), 400
        return render_template("issue.html", form={}, errors=[])

    @app.route("/certificates/bulk", methods=["GET", "POST"])
    @login_required
    def bulk_issue_page():
        result = None
        if request.method == "POST":
            upload = request.files.get("excel_file")
            if upload is None or not upload.filename:
                flash("Please choose an Excel (.xlsx) file to upload.", "danger")
                return redirect(url_for("bulk_issue_page"))
            if not upload.filename.lower().endswith(".xlsx"):
                flash("Only .xlsx Excel workbooks are supported.", "danger")
                return redirect(url_for("bulk_issue_page"))
            try:
                result = bulk_service.bulk_issue(repo, config_obj, upload.read(), admin_id=g.admin["id"])
            except ValidationError as exc:
                flash(str(exc), "danger")
                return redirect(url_for("bulk_issue_page"))
            if result.errors:
                flash(
                    f"Bulk issuance finished: {result.success_count} issued, {result.failure_count} rows failed.",
                    "warning" if result.success_count else "danger",
                )
            else:
                flash(f"Bulk issuance finished: {result.success_count} certificates issued.", "success")
            return render_template("bulk.html", result=result)
        return render_template("bulk.html", result=None)

    @app.get("/certificates/template.xlsx")
    @login_required
    def download_template():
        return send_file(
            io_bytes(bulk_service.build_excel_template()),
            as_attachment=True,
            download_name="certishield_bulk_template.xlsx",
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    @app.get("/certificates")
    @login_required
    def certificates_list():
        page = max(int(request.args.get("page", 1) or 1), 1)
        per_page = 15
        filters = {
            "query": Helpers.clean_text(request.args.get("q", "")),
            "faculty": Helpers.clean_text(request.args.get("faculty", "")),
            "department": Helpers.clean_text(request.args.get("department", "")),
            "year": Helpers.clean_text(request.args.get("year", "")),
            "source": Helpers.clean_text(request.args.get("source", "")),
        }
        records, total = repo.search_certificates(limit=per_page, offset=(page - 1) * per_page, **filters)
        pages = max((total + per_page - 1) // per_page, 1)
        return render_template(
            "records.html",
            records=records,
            total=total,
            page=page,
            pages=pages,
            filters=filters,
            faculties=repo.distinct_values("faculty"),
            years=repo.distinct_values("year"),
        )

    @app.get("/certificates/<cert_id>")
    @login_required
    def certificate_detail(cert_id):
        record = repo.get_certificate(cert_id)
        if record is None:
            flash(f"Certificate {cert_id} was not found.", "warning")
            return redirect(url_for("certificates_list"))
        verification = verify_certificate(repo, config_obj, record["cert_id"], admin_id=g.admin["id"], ip_address=request.remote_addr or "")
        return render_template("detail.html", record=record, verification=verification)

    @app.get("/certificates/<cert_id>/download")
    @login_required
    def certificate_pdf(cert_id):
        record = repo.get_certificate(cert_id)
        if record is None:
            return jsonify({"ok": False, "error": "Certificate not found."}), 404
        from app.services.pdf_service import CertificateGenerator

        pdf_path = CertificateGenerator(config_obj).generate(record)
        return send_file(
            pdf_path,
            as_attachment=True,
            download_name=f"{record['cert_id']}_{Helpers.safe_filename(record['student_name'])}.pdf",
            mimetype="application/pdf",
        )

    @app.get("/verify")
    def verify_page():
        cert_id = Helpers.clean_text(request.args.get("cert_id", ""))
        result = None
        if cert_id:
            result = verify_certificate(repo, config_obj, cert_id, admin_id=g.admin["id"] if g.admin else None, ip_address=request.remote_addr or "")
        return render_template("verify.html", result=result, cert_id=cert_id)

    @app.get("/verify/<cert_id>")
    def verify_certificate_page(cert_id):
        result = verify_certificate(repo, config_obj, cert_id, admin_id=g.admin["id"] if g.admin else None, ip_address=request.remote_addr or "")
        return render_template("verify.html", result=result, cert_id=result["cert_id"])

    @app.get("/audit")
    @login_required
    def audit_page():
        logs = repo.recent_audit_logs(limit=300)
        return render_template("audit.html", logs=logs)

    # --------------------------------------------------------------------- APIs
    @app.get("/api/health")
    def api_health():
        return jsonify({"ok": True, "service": "CertiShield", "institution": config_obj.INSTITUTION_NAME})

    @app.post("/api/verify")
    def api_verify():
        data = request.get_json(silent=True) or {}
        cert_id = Helpers.clean_text(data.get("cert_id", ""))
        result = verify_certificate(repo, config_obj, cert_id, admin_id=g.admin["id"] if g.admin else None, ip_address=request.remote_addr or "")
        safe_cert = None
        if result["certificate"]:
            cert = dict(result["certificate"])
            cert.pop("issued_by", None)
            cert.pop("signature", None)
            safe_cert = cert
        return jsonify(
            {
                "ok": result["verified"],
                "status": result["status"],
                "message": result["message"],
                "certificate": safe_cert,
            }
        )

    @app.post("/api/login")
    def api_login():
        data = request.get_json(silent=True) or {}
        email = Helpers.clean_text(data.get("email", "")).lower()
        password = data.get("password") or ""
        admin = repo.get_admin_by_email(email) if email else None
        if admin and admin.get("is_active") and _password_ok(password, admin["password_hash"]):
            _login_session(admin)
            repo.log_event("admin_login", "success", admin_id=admin["id"], details={"email": email, "ip": request.remote_addr})
            return jsonify({"ok": True, "admin": {"id": admin["id"], "name": admin["name"], "email": admin["email"]}})
        repo.log_event("admin_login", "failed", details={"email": email, "ip": request.remote_addr})
        return jsonify({"ok": False, "error": "Invalid email or password."}), 401

    @app.post("/api/logout")
    @api_login_required
    def api_logout():
        repo.log_event("admin_logout", "success", admin_id=g.admin["id"])
        session.clear()
        return jsonify({"ok": True})

    @app.get("/api/certificates")
    @api_login_required
    def api_certificates():
        try:
            page = max(int(request.args.get("page", 1) or 1), 1)
            per_page = min(max(int(request.args.get("per_page", 20) or 20), 1), 100)
        except ValueError:
            return jsonify({"ok": False, "error": "Invalid pagination values."}), 400
        records, total = repo.search_certificates(
            query=Helpers.clean_text(request.args.get("q", "")),
            faculty=Helpers.clean_text(request.args.get("faculty", "")),
            department=Helpers.clean_text(request.args.get("department", "")),
            year=Helpers.clean_text(request.args.get("year", "")),
            source=Helpers.clean_text(request.args.get("source", "")),
            limit=per_page,
            offset=(page - 1) * per_page,
        )
        for record in records:
            record.pop("signature", None)
        return jsonify({"ok": True, "total": total, "page": page, "per_page": per_page, "certificates": records})

    @app.post("/api/certificates")
    @api_login_required
    def api_issue_certificate():
        data = request.get_json(silent=True) or {}
        try:
            record = issue_certificate(repo, config_obj, data, admin_id=g.admin["id"])
        except ValidationError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400
        safe = dict(record)
        safe.pop("issued_by", None)
        safe.pop("signature", None)
        return jsonify({"ok": True, "certificate": safe}), 201

    @app.get("/api/certificates/<cert_id>")
    @api_login_required
    def api_get_certificate(cert_id):
        record = repo.get_certificate(cert_id)
        if record is None:
            return jsonify({"ok": False, "error": "Certificate not found."}), 404
        verification = verify_certificate(repo, config_obj, record["cert_id"], admin_id=g.admin["id"], ip_address=request.remote_addr or "")
        safe = dict(record)
        safe.pop("issued_by", None)
        return jsonify({"ok": True, "certificate": safe, "verification": {"verified": verification["verified"], "status": verification["status"]}})

    @app.get("/api/certificates/<cert_id>/verify")
    def api_verify_certificate(cert_id):
        result = verify_certificate(repo, config_obj, cert_id, admin_id=g.admin["id"] if g.admin else None, ip_address=request.remote_addr or "")
        return jsonify({"ok": result["verified"], "status": result["status"], "message": result["message"]})

    @app.get("/api/admin/profile")
    @api_login_required
    def api_profile():
        return jsonify({"ok": True, "admin": {"id": g.admin["id"], "name": g.admin["name"], "email": g.admin["email"]}})

    @app.post("/api/admin/password")
    @api_login_required
    def api_change_password():
        data = request.get_json(silent=True) or {}
        current = data.get("current_password") or ""
        new = data.get("new_password") or ""
        confirm = data.get("confirm_password") or ""
        if not g.admin.get("password_hash") or not _password_ok(current, g.admin["password_hash"]):
            return jsonify({"ok": False, "error": "Current password is incorrect."}), 400
        try:
            validate_password(new)
        except ValidationError as exc:
            return jsonify({"ok": False, "error": str(exc)}), 400
        if new != confirm:
            return jsonify({"ok": False, "error": "New password and confirmation do not match."}), 400
        repo.update_admin_password(g.admin["id"], _hash_password(new))
        repo.log_event("admin_password_changed", "success", admin_id=g.admin["id"])
        return jsonify({"ok": True, "message": "Password updated."})

    @app.get("/api/audit")
    @api_login_required
    def api_audit():
        return jsonify({"ok": True, "logs": repo.recent_audit_logs(limit=200)})

    @app.get("/certificates/export.xlsx")
    @login_required
    def export_excel():
        filters = {
            "query": Helpers.clean_text(request.args.get("q", "")),
            "faculty": Helpers.clean_text(request.args.get("faculty", "")),
            "department": Helpers.clean_text(request.args.get("department", "")),
            "year": Helpers.clean_text(request.args.get("year", "")),
            "source": Helpers.clean_text(request.args.get("source", "")),
        }
        records = repo.all_certificates_for_export(**filters)
        return send_file(
            io_bytes(bulk_service.build_records_excel(records, config_obj)),
            as_attachment=True,
            download_name="certishield_certificates.xlsx",
            mimetype="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )

    @app.get("/certificates/export.zip")
    @login_required
    def export_zip():
        filters = {
            "query": Helpers.clean_text(request.args.get("q", "")),
            "faculty": Helpers.clean_text(request.args.get("faculty", "")),
            "department": Helpers.clean_text(request.args.get("department", "")),
            "year": Helpers.clean_text(request.args.get("year", "")),
            "source": Helpers.clean_text(request.args.get("source", "")),
        }
        records = repo.all_certificates_for_export(**filters)
        return send_file(
            io_bytes(bulk_service.build_certificate_zip(records, config_obj)),
            as_attachment=True,
            download_name="certishield_certificates.zip",
            mimetype="application/zip",
        )

    return app


def io_bytes(data: bytes):
    import io

    return io.BytesIO(data)