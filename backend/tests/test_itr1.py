"""ITR-1 draft: numbers match the regime comparison, eligibility, file download, schema validation."""
import json

from taxsync.itr import itr1 as I

from test_api import H, PDF, app, client, upload  # noqa: F401  (app is the fixture)


def _case(c, inputs):
    cid = c.post("/api/cases", json={"user_inputs": inputs}, headers=H).get_json()["id"]
    upload(c, cid, (PDF + b"itr", "f16.pdf"))
    c.post(f"/api/cases/{cid}/calculate", headers=H)
    return cid


def test_itr1_old_and_new_regime_numbers(app):
    c = client(app, "itr1@test.in")
    cid = _case(c, {"80c": 150000})
    old = c.get(f"/api/cases/{cid}/itr1?regime=old").get_json()
    inc = old["itr"]["ITR"]["ITR1"]["ITR1_IncomeDeductions"]
    assert (inc["GrossSalary"], inc["DeductionUs16ia"], inc["IncomeFromSal"]) == (1500000, 50000, 1450000)
    assert inc["DeductUndChapVIA"]["Section80C"] == 150000 and inc["TotalIncome"] == 1300000
    tc = old["itr"]["ITR"]["ITR1"]["ITR1_TaxComputation"]
    assert tc["NetTaxLiability"] == 210600 and old["itr"]["ITR"]["ITR1"]["FilingStatus"]["OptOutNewTaxRegime"] == "Y"
    paid = old["itr"]["ITR"]["ITR1"]["TaxPaid"]
    assert paid["TaxesPaid"]["TDS"] == 90000 and paid["BalTaxPayable"] == 120600
    assert old["itr"]["ITR"]["ITR1"]["PersonalInfo"]["PAN"] == "ABCPE1234F"
    sal = old["itr"]["ITR"]["ITR1"]["TDSonSalaries"]["TDSonSalary"][0]
    assert sal["EmployerOrDeductorOrCollectDetl"]["TAN"] == "ABCD12345E" and sal["TotalTDSSal"] == 90000
    new = c.get(f"/api/cases/{cid}/itr1").get_json()                      # default: the cheaper regime
    assert new["check"]["regime"] == "new" and new["check"]["eligible"]
    n = new["itr"]["ITR"]["ITR1"]
    assert n["ITR1_IncomeDeductions"]["DeductionUs16ia"] == 75000 and n["ITR1_IncomeDeductions"]["DeductUndChapVIA"]["Section80C"] == 0
    assert n["ITR1_TaxComputation"]["NetTaxLiability"] == 97500 and n["FilingStatus"]["OptOutNewTaxRegime"] == "N"
    assert new["check"]["validated"] is False and new["check"]["to_complete"]
    assert any(w["code"] == "payable" for w in new["check"]["warnings"])


def test_itr1_file_download(app):
    c = client(app, "itr1file@test.in")
    cid = _case(c, {})
    r = c.get(f"/api/cases/{cid}/itr1/file?regime=new")
    assert r.status_code == 200 and "attachment" in r.headers["Content-Disposition"]
    body = json.loads(r.data)
    assert list(body) == ["ITR"] and isinstance(body["ITR"]["ITR1"]["ITR1_TaxComputation"]["NetTaxLiability"], int)
    assert c.get(f"/api/cases/{cid}/itr1?regime=both").status_code == 400
    assert client(app, "itr1other@test.in").get(f"/api/cases/{cid}/itr1").status_code == 404


def test_itr1_validates_against_an_installed_schema(app, tmp_path, monkeypatch):
    schema = {"$schema": "http://json-schema.org/draft-04/schema#", "type": "object", "required": ["ITR"],
              "properties": {"ITR": {"type": "object", "properties": {"ITR1": {
                  "type": "object", "required": ["Verification", "PersonalInfo"],
                  "properties": {"PersonalInfo": {"type": "object", "required": ["PAN", "DOB"]}}}}}}}
    (tmp_path / "ITR-1_2026_Main_V1.1.json").write_text(json.dumps(schema))
    monkeypatch.setattr(I, "SCHEMA_DIR", tmp_path)
    c = client(app, "itr1schema@test.in")
    cid = _case(c, {})
    chk = c.get(f"/api/cases/{cid}/itr1").get_json()["check"]
    assert chk["validated"] and chk["schema"] == "ITR-1_2026_Main_V1.1.json" and not chk["valid"]
    msgs = " ".join(e["message"] for e in chk["schema_errors"])
    assert "Verification" in msgs and "DOB" in msgs
