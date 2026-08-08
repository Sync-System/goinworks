"""Coverage for the money-critical and trust-critical paths.

Every test here exists because a real bug or intentional decision was found in
these areas — see the corresponding fix in app/routers/*.py. Keep this file
focused on "would a bug here cost someone money or let an unverified worker
work" rather than exhaustive endpoint coverage.
"""

from datetime import UTC, datetime, timedelta

from tests.conftest import auth_headers


def _post_job(client, customer, **overrides):
    body = {
        "title": "Fix wiring",
        "description": "Living room sockets dead",
        "category": "electrician",
        "country": "PK",
        "city": "karachi",
        "area": "Clifton",
        "budget_min": 4000,
        "budget_max": 9000,
    }
    body.update(overrides)
    res = client.post("/jobs", json=body, headers=auth_headers(customer.id, "customer"))
    assert res.status_code == 200, res.text
    return res.json()


def _wallet_balance(client, worker) -> int:
    res = client.get("/wallet/me", headers=auth_headers(worker.id, "worker"))
    assert res.status_code == 200
    return res.json()["balance_minor"]


def _ledger_sum(db_session, worker_id) -> int:
    from sqlalchemy import func, select

    from app.models import WalletLedger

    return db_session.scalar(
        select(func.coalesce(func.sum(WalletLedger.amount_minor), 0)).where(
            WalletLedger.user_id == worker_id
        )
    )


class TestFeeChargeAndRefund:
    def test_fee_charged_on_accept_and_refunded_on_cancel(self, client, make_user, db_session):
        customer = make_user(role="customer", phone="03001110001")
        worker = make_user(
            role="worker", phone="03001110002", skills=["electrician"], wallet_balance=0
        )

        job = _post_job(client, customer)
        bid = client.post(
            f"/jobs/{job['id']}/bids",
            json={"amount": 6000, "message": "can do", "eta": "30 min"},
            headers=auth_headers(worker.id, "worker"),
        )
        assert bid.status_code == 200, bid.text
        bid_id = bid.json()["id"]

        accept = client.post(
            f"/jobs/{job['id']}/accept/{bid_id}", headers=auth_headers(customer.id, "customer")
        )
        assert accept.status_code == 200, accept.text
        assert accept.json()["platform_fee_minor"] == 600  # 10% of 6000, exact — Decimal math

        assert _wallet_balance(client, worker) == -600
        assert _ledger_sum(db_session, worker.id) == -600

        cancel = client.post(f"/jobs/{job['id']}/cancel", headers=auth_headers(customer.id, "customer"))
        assert cancel.status_code == 200, cancel.text

        # Refund must bring the wallet back to exactly zero, not just "less negative".
        assert _wallet_balance(client, worker) == 0
        assert _ledger_sum(db_session, worker.id) == 0

    def test_negative_balance_blocks_further_bids_until_topped_up(self, client, make_user):
        customer = make_user(role="customer", phone="03001110003")
        worker = make_user(role="worker", phone="03001110004", skills=["electrician"])

        job1 = _post_job(client, customer)
        bid1 = client.post(
            f"/jobs/{job1['id']}/bids",
            json={"amount": 6000},
            headers=auth_headers(worker.id, "worker"),
        ).json()
        client.post(f"/jobs/{job1['id']}/accept/{bid1['id']}", headers=auth_headers(customer.id, "customer"))

        job2 = _post_job(client, customer, title="Second job")
        blocked = client.post(
            f"/jobs/{job2['id']}/bids",
            json={"amount": 5000},
            headers=auth_headers(worker.id, "worker"),
        )
        assert blocked.status_code == 402

        # Top up (demo path) brings the balance back to non-negative — bidding unblocks.
        client.post(
            "/wallet/topup", json={"amount_minor": 600}, headers=auth_headers(worker.id, "worker")
        )
        unblocked = client.post(
            f"/jobs/{job2['id']}/bids",
            json={"amount": 5000},
            headers=auth_headers(worker.id, "worker"),
        )
        assert unblocked.status_code == 200, unblocked.text


class TestWalletReconciliation:
    def test_reconcile_reports_no_mismatch_after_normal_flow(self, client, make_user):
        admin = make_user(role="admin", phone="03001110005")
        customer = make_user(role="customer", phone="03001110006")
        worker = make_user(role="worker", phone="03001110007", skills=["electrician"])

        job = _post_job(client, customer)
        bid = client.post(
            f"/jobs/{job['id']}/bids", json={"amount": 7000}, headers=auth_headers(worker.id, "worker")
        ).json()
        client.post(f"/jobs/{job['id']}/accept/{bid['id']}", headers=auth_headers(customer.id, "customer"))

        res = client.get("/admin/wallet/reconcile", headers=auth_headers(admin.id, "admin"))
        assert res.status_code == 200
        assert res.json()["mismatches"] == []


class TestTopupApproval:
    def test_manual_topup_credits_wallet_only_after_admin_approval(self, client, make_user):
        admin = make_user(role="admin", phone="03001110008")
        worker = make_user(role="worker", phone="03001110009")

        req = client.post(
            "/wallet/topup/request",
            json={"amount_minor": 10_000, "method": "jazzcash", "provider_reference": "TID123"},
            headers=auth_headers(worker.id, "worker"),
        )
        assert req.status_code == 200
        assert _wallet_balance(client, worker) == 0  # not credited yet

        topup_id = req.json()["id"]
        approve = client.post(
            f"/admin/topups/{topup_id}/approve", headers=auth_headers(admin.id, "admin")
        )
        assert approve.status_code == 200
        assert _wallet_balance(client, worker) == 10_000

    def test_rejected_topup_never_credits_wallet(self, client, make_user):
        admin = make_user(role="admin", phone="03001110010")
        worker = make_user(role="worker", phone="03001110011")

        req = client.post(
            "/wallet/topup/request",
            json={"amount_minor": 5000, "method": "bank_transfer"},
            headers=auth_headers(worker.id, "worker"),
        ).json()
        client.post(
            f"/admin/topups/{req['id']}/reject",
            json={"reason": "Reference not found"},
            headers=auth_headers(admin.id, "admin"),
        )
        assert _wallet_balance(client, worker) == 0


class TestDispatchAndMatching:
    def test_feed_only_shows_matching_open_nonexpired_jobs(self, client, make_user):
        customer = make_user(role="customer", phone="03001110012")
        electrician = make_user(role="worker", phone="03001110013", skills=["electrician"])
        cook = make_user(role="worker", phone="03001110014", skills=["cook"])

        _post_job(client, customer, title="Fix wiring", category="electrician")
        _post_job(client, customer, title="Cook dinner", category="cook", city="lahore")

        feed = client.get("/jobs/feed", headers=auth_headers(electrician.id, "worker")).json()
        titles = [j["title"] for j in feed["jobs"]]
        assert "Fix wiring" in titles
        assert "Cook dinner" not in titles  # wrong category

        feed2 = client.get("/jobs/feed", headers=auth_headers(cook.id, "worker")).json()
        titles2 = [j["title"] for j in feed2["jobs"]]
        assert "Cook dinner" not in titles2  # right skill, wrong city

    def test_expired_job_auto_expires_and_blocks_new_bids(self, client, make_user, db_session):
        from app.models import Job

        customer = make_user(role="customer", phone="03001110015")
        worker = make_user(role="worker", phone="03001110016", skills=["electrician"])
        job = _post_job(client, customer)

        row = db_session.get(Job, job["id"])
        row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
        db_session.add(row)
        db_session.commit()

        listed = client.get("/jobs?status=open").json()
        assert job["id"] not in [j["id"] for j in listed]

        bid = client.post(
            f"/jobs/{job['id']}/bids", json={"amount": 5000}, headers=auth_headers(worker.id, "worker")
        )
        assert bid.status_code == 400

    def test_offline_worker_gets_empty_feed(self, client, make_user):
        customer = make_user(role="customer", phone="03001110017")
        worker = make_user(role="worker", phone="03001110018", skills=["electrician"])
        _post_job(client, customer)

        client.patch(
            "/users/me", json={"is_worker_available": False}, headers=auth_headers(worker.id, "worker")
        )
        feed = client.get("/jobs/feed", headers=auth_headers(worker.id, "worker")).json()
        assert feed["available"] is False
        assert feed["jobs"] == []


class TestKycGate:
    def test_pending_kyc_can_bid_rejected_cannot(self, client, make_user):
        customer = make_user(role="customer", phone="03001110019")
        pending_worker = make_user(
            role="worker", phone="03001110020", skills=["electrician"], kyc_status="pending"
        )
        rejected_worker = make_user(
            role="worker", phone="03001110021", skills=["electrician"], kyc_status="rejected"
        )

        job = _post_job(client, customer)
        ok = client.post(
            f"/jobs/{job['id']}/bids", json={"amount": 5000}, headers=auth_headers(pending_worker.id, "worker")
        )
        assert ok.status_code == 200, ok.text

        job2 = _post_job(client, customer, title="Second")
        blocked = client.post(
            f"/jobs/{job2['id']}/bids",
            json={"amount": 5000},
            headers=auth_headers(rejected_worker.id, "worker"),
        )
        assert blocked.status_code == 403

    def test_admin_verify_and_reject(self, client, make_user):
        admin = make_user(role="admin", phone="03001110022")
        worker = make_user(role="worker", phone="03001110023", kyc_status="pending")

        verify = client.post(f"/admin/kyc/{worker.id}/verify", headers=auth_headers(admin.id, "admin"))
        assert verify.status_code == 200
        assert verify.json()["kyc_status"] == "verified"

        reject = client.post(
            f"/admin/kyc/{worker.id}/reject",
            json={"reason": "Blurry document"},
            headers=auth_headers(admin.id, "admin"),
        )
        assert reject.status_code == 200
        assert reject.json()["kyc_status"] == "rejected"


class TestDualConfirmCompletion:
    def _accepted_job(self, client, make_user):
        customer = make_user(role="customer", phone="03001110024")
        worker = make_user(role="worker", phone="03001110025", skills=["electrician"])
        job = _post_job(client, customer)
        bid = client.post(
            f"/jobs/{job['id']}/bids", json={"amount": 6000}, headers=auth_headers(worker.id, "worker")
        ).json()
        client.post(f"/jobs/{job['id']}/accept/{bid['id']}", headers=auth_headers(customer.id, "customer"))
        return customer, worker, job

    def test_worker_cannot_unilaterally_complete(self, client, make_user):
        customer, worker, job = self._accepted_job(client, make_user)

        mark_done = client.post(f"/jobs/{job['id']}/complete", headers=auth_headers(worker.id, "worker"))
        assert mark_done.status_code == 200
        assert mark_done.json()["status"] == "pending_completion"

        again = client.post(f"/jobs/{job['id']}/complete", headers=auth_headers(worker.id, "worker"))
        assert again.status_code == 400  # can't finalize their own job

        detail = client.get(f"/jobs/{job['id']}").json()
        assert detail["status"] == "pending_completion"

    def test_customer_confirmation_finalizes(self, client, make_user):
        customer, worker, job = self._accepted_job(client, make_user)
        client.post(f"/jobs/{job['id']}/complete", headers=auth_headers(worker.id, "worker"))

        confirm = client.post(f"/jobs/{job['id']}/complete", headers=auth_headers(customer.id, "customer"))
        assert confirm.status_code == 200
        assert confirm.json()["status"] == "completed"

    def test_customer_can_complete_directly_without_waiting(self, client, make_user):
        customer, worker, job = self._accepted_job(client, make_user)
        direct = client.post(f"/jobs/{job['id']}/complete", headers=auth_headers(customer.id, "customer"))
        assert direct.status_code == 200
        assert direct.json()["status"] == "completed"


class TestLoginLockout:
    def test_lockout_after_repeated_failures(self, client, make_user):
        make_user(role="customer", phone="03001110026")

        for _ in range(5):
            res = client.post("/auth/login", json={"phone": "03001110026", "password": "wrong"})
            assert res.status_code == 401

        locked = client.post("/auth/login", json={"phone": "03001110026", "password": "Demo1234!"})
        assert locked.status_code == 423


class TestOtpGatedRegistration:
    def test_register_requires_correct_otp(self, client, monkeypatch):
        captured = {}

        def fake_send(phone, code):
            captured["code"] = code

        monkeypatch.setattr("app.routers.auth.send_otp_sms", fake_send)

        req = client.post("/auth/otp/request", json={"phone": "03001110027", "purpose": "register"})
        assert req.status_code == 200
        assert "code" in captured

        wrong = client.post(
            "/auth/register",
            json={
                "phone": "03001110027",
                "full_name": "New Worker",
                "password": "Demo1234!",
                "role": "worker",
                "otp_code": "000000" if captured["code"] != "000000" else "111111",
            },
        )
        assert wrong.status_code == 400

        ok = client.post(
            "/auth/register",
            json={
                "phone": "03001110027",
                "full_name": "New Worker",
                "password": "Demo1234!",
                "role": "worker",
                "otp_code": captured["code"],
            },
        )
        assert ok.status_code == 200, ok.text

    def test_otp_cannot_be_reused(self, client, monkeypatch, db_session):
        """A consumed code must not verify again for the same phone.

        Registration itself can't be replayed end-to-end (a second attempt on the
        same phone 409s before OTP is even checked), so this exercises the
        consume-once guard directly at the point where it actually lives.
        """
        from fastapi import HTTPException

        from app.routers.auth import _verify_and_consume_otp

        captured = {}
        monkeypatch.setattr("app.routers.auth.send_otp_sms", lambda phone, code: captured.__setitem__("code", code))
        client.post("/auth/otp/request", json={"phone": "03001110030", "purpose": "register"})

        _verify_and_consume_otp(db_session, "03001110030", "register", captured["code"])
        db_session.commit()

        try:
            _verify_and_consume_otp(db_session, "03001110030", "register", captured["code"])
            assert False, "expected the second verification of a consumed code to fail"
        except HTTPException as exc:
            assert exc.status_code == 400
