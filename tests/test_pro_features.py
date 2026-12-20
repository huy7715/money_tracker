import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from money_tracker.backend.manager import FinanceManager


def main():
    with tempfile.TemporaryDirectory() as folder:
        db = os.path.join(folder, "test.db")
        os.environ['MONEY_TRACKER_DB_PATH'] = db
        os.environ['APP_PASSWORD'] = ''
        from money_tracker.web import app as web_app
        m = web_app.manager

        # 1. Liabilities + Net Worth History
        cc_id = m.storage.add_asset("Visa Card", "Credit Card", 5_000_000)
        assert m.storage.get_asset_by_id(cc_id)["classification"] == "liability"
        nw = m.get_net_worth_history(6)
        assert len(nw["series"]) == 6
        assert nw["current"]["liabilities"] == 5_000_000.0
        assert nw["current"]["net_worth"] == nw["current"]["assets"] - 5_000_000.0
        print("PASS  Net Worth History & Liabilities")

        # 2. Atomic Linked Transfers (create -> update -> delete)
        assets = m.get_assets()
        a1, a2 = assets[0], assets[1]
        b1_orig, b2_orig = a1["amount"], a2["amount"]
        m.transfer(1_000_000, a1["id"], a2["id"], "Move cash", "2026-10-10 10:00:00")
        assert m.storage.get_asset_by_id(a1["id"])["amount"] == b1_orig - 1_000_000
        assert m.storage.get_asset_by_id(a2["id"])["amount"] == b2_orig + 1_000_000
        txs = m.storage.get_transactions()
        assert len(txs) == 2
        m.update_transaction(txs[0].id, 1_500_000, "Transfer", txs[0].type, txs[0].description, "2026-10-10 10:00:00")
        assert m.storage.get_asset_by_id(a1["id"])["amount"] == b1_orig - 1_500_000
        assert m.storage.get_asset_by_id(a2["id"])["amount"] == b2_orig + 1_500_000
        m.delete_transaction(txs[0].id)
        assert len(m.storage.get_transactions()) == 0
        assert m.storage.get_asset_by_id(a1["id"])["amount"] == b1_orig
        assert m.storage.get_asset_by_id(a2["id"])["amount"] == b2_orig
        print("PASS  Atomic Linked Transfers (create, sync edit, atomic delete)")

        # 3. Custom Categories & Tags
        m.storage.add_category("Cafe", "expense", "☕", "#8b5cf6")
        assert "Cafe" in m.storage.get_valid_category_names()
        m.add_transaction(55_000, "Cafe", "expense", "Highland cafe", "2026-11-05 09:00:00", tags=["work", "morning"])
        filtered = m.filter_transactions(tag="work")
        assert len(filtered["transactions"]) == 1
        assert "work" in filtered["transactions"][0]["tags"]
        print("PASS  Custom Categories & Tag Filtering")

        # 4. Auto-Categorization Rules + Retroactive Apply
        m.add_transaction(40_000, "Other", "expense", "GrabBike to office", "2026-11-06 08:00:00")
        m.storage.add_rule("grab", "Transport", match_type="contains", add_tag="commute")
        applied = m.apply_rules_to_history()
        assert applied["updated"] == 1 and applied["tagged"] == 1
        print("PASS  Auto-Categorization Rules + Retroactive Apply")

        # 5. CSV Import Preview (duplicate detection + rules) + Commit
        csv_text = "\n".join([
            "Date,Description,Amount,Type",
            "2026-11-05,Highland cafe,55000,expense",
            "2026-11-07,GrabCar airport,250000,expense",
            "2026-11-07,Monthly Salary,20000000,income",
        ])
        prev = m.preview_csv_import(csv_text)
        assert prev["total_rows"] == 3 and prev["duplicate_count"] == 1, prev
        grab_row = [r for r in prev["rows"] if "GrabCar" in r["description"]][0]
        assert grab_row["category"] == "Transport" and grab_row["tag"] == "commute", grab_row
        new_rows = [r for r in prev["rows"] if not r["is_duplicate"]]
        res_imp = m.commit_csv_import(new_rows)
        assert res_imp["imported"] == 2
        print("PASS  CSV Import Preview, Duplicate Detection & Commit")

        # 6. Bulk Update & Bulk Delete (delete an expense, keep the income row for report test)
        all_ids = [t.id for t in m.storage.get_transactions()]
        bu = m.bulk_update_transactions(all_ids[-2:], category="Food", add_tag="reviewed")
        assert bu["updated"] >= 1 and bu["tagged"] == 2
        bd = m.bulk_delete_transactions(all_ids[-1:])
        assert bd["deleted"] == 1
        print("PASS  Bulk Update & Bulk Delete")

        # 7. Enhanced Monthly Report (Savings Rate + MoM + Cash Flow)
        rep = m.get_monthly_report("2026-11")
        assert "savings_rate" in rep["summary"] and rep["summary"]["savings_rate"] > 0
        assert "comparison" in rep and len(rep["cash_flow"]) == 6
        print("PASS  Enhanced Monthly Report (Savings Rate, MoM, Cash Flow)")

        # 8. Flask endpoints smoke check
        c = web_app.app.test_client()
        for ep in ("/", "/reports", "/api/net-worth-history", "/api/categories", "/api/rules", "/api/tags"):
            r = c.get(ep)
            assert r.status_code == 200, (ep, r.status_code)
        print("PASS  All Flask endpoints return 200")
        source = m.storage.add_asset("Test source", "Bank", 500_000)
        funding = dict(name="Test savings", type="Bank", amount=120_000, source_asset_id=str(source))
        result = c.post("/api/assets", json=funding)
        assert result.status_code == 200
        target = result.get_json()["id"]
        assert m.storage.get_asset_by_id(target)["amount"] == 120_000
        assert m.storage.get_asset_by_id(source)["amount"] == 380_000
        count = len(m.storage.get_transactions())
        assert c.post("/api/assets", json=dict(funding, name="Invalid", source_asset_id=-1)).status_code == 400
        assert not any(a["name"] == "Invalid" for a in m.get_assets())
        try:
            m.transfer(100, source, -1, "Missing target")
            raise AssertionError("Missing target accepted")
        except ValueError:
            pass
        assert m.storage.get_asset_by_id(source)["amount"] == 380_000
        assert len(m.storage.get_transactions()) == count
        print("PASS  Initial funding and failed transfer rollback")

        payload = dict(client_id="retry", amount=50_000, type="expense", category="Food",
                       description="Lunch", asset_id=source, tags="test")
        assert c.post("/add", json=dict(payload, amount="Infinity")).status_code == 400
        assert c.post("/add", json=dict(payload, asset_id=-1)).status_code == 400
        assert c.post("/add", json=payload).status_code == 201
        web_app.manager = FinanceManager(db_path=db)
        assert c.post("/add", json=payload).get_json()["deduplicated"]
        assert c.post("/add", json=dict(payload, client_id="second")).status_code == 201
        assert len(m.storage.get_transactions()) == count + 2
        assert m.storage.get_asset_by_id(source)["amount"] == 280_000
        print("PASS  Retried and distinct offline submissions")

        os.environ["APP_PASSWORD"] = "Thử nghiệm"
        assert c.get("/api/data").status_code == 401
        assert c.post("/login", data={"password": "sai mật khẩu"}).status_code == 401
        assert c.post("/login", data={"password": os.environ["APP_PASSWORD"]}).status_code == 302
        assert c.get("/").status_code == 200
        c.get("/logout")
        assert c.get("/api/data").status_code == 401
        print("PASS  Unicode password and logout")
        print("\nALL PRO FEATURE TESTS PASSED")


if __name__ == "__main__":
    main()
