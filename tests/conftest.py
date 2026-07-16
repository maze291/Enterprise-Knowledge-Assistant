import textwrap

import pytest

from eka.index.store import build_index

FIXTURE_DOCS = {
    "vacation.md": """\
        ---
        doc_id: pol-a
        title: Vacation Policy
        policy_code: POL-A
        department: hr
        version: "1.0"
        status: active
        audience: [all]
        ---

        # Vacation Policy (POL-A)

        ## Accrual

        Employees accrue 12 vacation days per year. Accrual happens at the end of
        each completed month and appears on the payslip portal.

        ## Carryover

        Up to 3 unused vacation days may be carried into January of the next year.
        Carried days expire at the end of February and are not paid out.
        """,
    "salary-bands.md": """\
        ---
        doc_id: pol-b
        title: Salary Bands
        policy_code: POL-B
        department: hr
        version: "1.0"
        status: active
        audience: [hr]
        ---

        # Salary Bands (POL-B)

        ## Review Cycle

        Salary bands are reviewed each April by the compensation committee.

        ## Band Table

        Band E5 tops out at $210,000 base salary. Band E4 tops out at $175,000
        base salary. Offers above the band top require committee sign-off.
        """,
    "widget-v1.md": """\
        ---
        doc_id: pol-w-v1
        title: Widget Stipend Policy
        policy_code: POL-W
        department: finance
        version: "1.0"
        status: superseded
        superseded_by: pol-w-v2
        audience: [all]
        ---

        # Widget Stipend Policy (POL-W, v1.0)

        ## Stipend

        The widget stipend is $100 per year for every employee. Claims go through
        the payroll team with a paper form.
        """,
    "widget-v2.md": """\
        ---
        doc_id: pol-w-v2
        title: Widget Stipend Policy
        policy_code: POL-W
        department: finance
        version: "2.0"
        status: active
        supersedes: pol-w-v1
        audience: [all]
        ---

        # Widget Stipend Policy (POL-W, v2.0)

        ## Stipend

        The widget stipend is $150 per year for every employee. Claims are
        submitted in the portal and paid with the next payroll run.
        """,
    "errors.md": """\
        ---
        doc_id: guide-e
        title: Widget Error Guide
        policy_code: GUIDE-E
        department: product
        version: "1.0"
        status: active
        audience: [all]
        ---

        # Widget Error Guide (GUIDE-E)

        ## Error Codes

        Error WGT-4040 means the widget was not found in the registry. To resolve
        WGT-4040, restart the widget service from the admin console. Error
        WGT-5000 means the registry itself is unreachable and networking must be
        checked first.
        """,
    "atlas-sync.md": """\
        ---
        doc_id: guide-sync
        title: Atlas Sync Administrator Guide
        policy_code: GUIDE-SYNC
        department: product
        version: "1.0"
        status: active
        audience: [all]
        ---

        # Atlas Sync Administrator Guide

        ## Limits

        Atlas Sync synchronizes files up to 50 GB. Administrators can limit
        bandwidth during working hours.
        """,
    "atlas-connect.md": """\
        ---
        doc_id: guide-connect
        title: Atlas Connect Administrator Guide
        policy_code: GUIDE-CONNECT
        department: product
        version: "1.0"
        status: active
        audience: [all]
        ---

        # Atlas Connect Administrator Guide

        ## Single Sign-On

        Atlas Connect supports SAML 2.0 single sign-on and SCIM provisioning.
        """,
}


@pytest.fixture(scope="session")
def fixture_index(tmp_path_factory):
    root = tmp_path_factory.mktemp("eka-fixture")
    corpus = root / "corpus"
    corpus.mkdir()
    for name, content in FIXTURE_DOCS.items():
        (corpus / name).write_text(textwrap.dedent(content), encoding="utf-8")
    return build_index("heading", corpus_dir=corpus, out_root=root / "index")
