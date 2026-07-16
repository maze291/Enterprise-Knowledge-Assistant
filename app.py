"""Streamlit interface for the Enterprise Knowledge Assistant.

Three pages:
  Ask: grounded Q&A with citations, abstention, latency and trace
  Documents: corpus inventory, metadata and chunk inspector
  Evaluation: run the labelled suite and inspect failures
"""

from html import escape

import pandas as pd
import streamlit as st

from eka.config import (CONFIGS, LIFECYCLE_DIR, NASA_BASELINE, NASA_IMPROVED,
                        NASA_INDEX_DIR, ROLE_AUDIENCES)
from eka.eval.runner import compare, load_results, run_suite
from eka.index.store import index_exists, load_index
from eka.ingest.lifecycle import LifecycleManager
from eka.rag.answer import answer
from eka.rag.provider import generator_from_env
from eka.ui import decision_notice

st.set_page_config(page_title="Enterprise Knowledge & Policy Assistant",
                   page_icon=":material/policy:", layout="wide")


APP_CSS = """
<style>
    :root {
        --paper: #f7f4ed;
        --ink: #172830;
        --muted: #5f6c70;
        --line: #c7ccc7;
        --navy: #173f52;
        --blue: #2b6f89;
        --blue-soft: #dcebef;
        --amber-soft: #f3e7c8;
    }
    [data-testid="stAppViewContainer"] {
        background:
            linear-gradient(90deg, rgba(23, 63, 82, .035) 1px, transparent 1px),
            var(--paper);
        background-size: 32px 32px;
    }
    [data-testid="stHeader"] { background: transparent; }
    [data-testid="stToolbar"], #MainMenu, footer { visibility: hidden; }
    [data-testid="stMainBlockContainer"] {
        max-width: 1180px;
        padding-top: 2.1rem;
        padding-bottom: 4rem;
    }
    h1, h2, h3 {
        color: var(--ink);
        letter-spacing: -0.035em;
    }
    p, label, [data-testid="stCaptionContainer"] { color: var(--muted); }
    .eka-hero {
        border-top: 5px solid var(--navy);
        border-bottom: 1px solid var(--line);
        padding: 1.15rem 0 1.25rem;
        margin-bottom: 1rem;
    }
    .eka-kicker {
        color: var(--blue);
        font-size: .76rem;
        font-weight: 750;
        letter-spacing: .14em;
        text-transform: uppercase;
    }
    .eka-hero h1 {
        font-size: clamp(2.15rem, 5vw, 4.35rem);
        line-height: .98;
        margin: .5rem 0 .75rem;
        max-width: 920px;
    }
    .eka-hero p {
        font-size: 1.05rem;
        line-height: 1.6;
        margin: 0;
        max-width: 780px;
    }
    .eka-section-label {
        color: var(--blue);
        font-size: .72rem;
        font-weight: 750;
        letter-spacing: .12em;
        margin-top: 1.35rem;
        text-transform: uppercase;
    }
    .eka-decision {
        border-left: 5px solid var(--navy);
        margin: 1.25rem 0 1rem;
        padding: .9rem 1rem .95rem 1.1rem;
    }
    .eka-decision--answered { background: var(--blue-soft); }
    .eka-decision--abstained {
        background: var(--amber-soft);
        border-left-color: #9a6a16;
    }
    .eka-decision strong {
        color: var(--ink);
        display: block;
        font-size: 1rem;
        margin-bottom: .18rem;
    }
    .eka-decision span { color: #425158; }
    div[data-testid="stButton"] > button,
    div[data-testid="stBaseButton-primary"] > button {
        border-radius: 2px;
        font-weight: 700;
        letter-spacing: .01em;
    }
    button[kind="primary"] {
        background: var(--navy) !important;
        border-color: var(--navy) !important;
        color: white !important;
    }
    [data-testid="stSegmentedControl"] button[aria-pressed="true"] {
        background: var(--navy) !important;
        color: white !important;
    }
    [data-testid="stPills"] button {
        background: rgba(255,255,255,.5);
        border-color: #aeb8b7;
    }
    [data-testid="stExpander"], [data-testid="stVerticalBlockBorderWrapper"] {
        border-color: var(--line);
        border-radius: 3px;
    }
</style>
"""


st.markdown(APP_CSS, unsafe_allow_html=True)


@st.cache_resource(show_spinner="Loading index…")
def get_index(variant: str, profile: str = "meridian"):
    return load_index(variant, root=NASA_INDEX_DIR) if profile == "nasa" else load_index(variant)


MERIDIAN_EXAMPLES = [
    "Can I claim a monitor now if I used the home-office stipend last year?",
    "I've got a $2,800 New York trip next month. What needs approval?",
    "VPN keeps dropping while I'm remote. What should I try first?",
    "What happens before someone can be terminated for misconduct?",
]

NASA_EXAMPLES = [
    "What exactly does SWE-002 ask the Chief Engineer's office to do?",
    "I'm reading NPR 7150.2C, should I be using 7150.2D instead?",
    "Where does 7150.2D talk about SWE-004?",
    "Does 1382.1B say when a Privacy Threshold Analysis is required?",
    "A colleague says 3600.2B guarantees five telework days. Is that actually in the directive?",
]


def page_ask():
    st.markdown('<div class="eka-section-label">Question</div>', unsafe_allow_html=True)
    col_heading, col_settings = st.columns([4, 1])
    with col_heading:
        st.subheader("Ask the document set")
        st.caption("Write the question the way you would ask a policy owner. The answer stays tied to cited passages.")
    with col_settings:
        settings = st.popover("Query settings", use_container_width=True)
    with settings:
        profile_label = st.selectbox(
            "Corpus", ["NASA NODIS snapshot", "Meridian test corpus"]
        )
        profile = "nasa" if profile_label.startswith("NASA") else "meridian"
        role = st.selectbox("Your role (access filter)", sorted(ROLE_AUDIENCES))
        cfg_name = st.selectbox("Pipeline configuration", list(CONFIGS), index=1)
        hosted = generator_from_env()
        modes = ["Offline extractive"] + ([f"Hosted ({hosted.name})"] if hosted else [])
        generation_mode = st.selectbox("Generation mode", modes)
        generator = hosted if generation_mode.startswith("Hosted") else None
        st.caption(
            "Hosted mode sends the question and retrieved evidence to the configured provider."
            if generator else
            "Offline mode is deterministic and does not send document content externally."
        )

    examples = NASA_EXAMPLES if profile == "nasa" else MERIDIAN_EXAMPLES
    saved = st.pills(
        "Saved questions",
        examples,
        selection_mode="single",
        key=f"saved_question_{profile}",
        help="A few prompts kept from ordinary testing, not the evaluation set.",
    )
    applied = (profile, saved)
    if saved and st.session_state.get("_applied_saved_question") != applied:
        st.session_state["question_input"] = saved
        st.session_state["_applied_saved_question"] = applied

    question = st.text_area(
        "Question",
        key="question_input",
        height=112,
        placeholder="Ask about a requirement, responsibility, effective version, or decision rule…",
    )
    go_col, note_col = st.columns([1, 4])
    with go_col:
        go = st.button("Search and answer", type="primary", width="stretch")
    with note_col:
        st.caption("Public NASA snapshot · page-aware citations · deterministic offline mode by default")

    if not (go and question.strip()):
        return
    cfg = ({"baseline": NASA_BASELINE, "improved": NASA_IMPROVED}[cfg_name]
           if profile == "nasa" else CONFIGS[cfg_name])
    has_index = (
        index_exists(cfg.index_variant, root=NASA_INDEX_DIR)
        if profile == "nasa" else index_exists(cfg.index_variant)
    )
    if not has_index:
        command = (f"python scripts/sync_and_index.py --variant {cfg.index_variant}"
                   if profile == "nasa" else
                   "python scripts/build_corpus.py; python scripts/ingest.py")
        st.error(f"Missing {profile} {cfg.index_variant} index. Run `{command}`.")
        return
    index = get_index(cfg.index_variant, profile)
    with st.spinner("Retrieving and answering…"):
        res = answer(index, question.strip(), role, cfg,
                     generator=generator, save_trace=True)

    notice = decision_notice(res, cfg.evidence_threshold)
    st.markdown(
        f'<div class="eka-decision eka-decision--{notice.kind}">'
        f'<strong>{escape(notice.title)}</strong>'
        f'<span>{escape(notice.detail)}</span></div>',
        unsafe_allow_html=True,
    )
    st.markdown(res.text)

    t = res.timings
    st.caption(f"retrieval {t['retrieval_ms']} ms, generation {t['generation_ms']} ms, "
               f"total {t['total_ms']} ms, {res.trace['access_filtered_chunks']} chunks "
               f"hidden by access control")

    if res.citations:
        st.markdown("**Evidence**")
        for c in res.citations:
            page = f", p. {c.page_start}" if c.page_start else ""
            flag = " (superseded)" if c.status == "superseded" else ""
            with st.expander(f"[{c.n}] {c.title}: {c.heading} (v{c.version}{page}){flag}"):
                st.markdown("> " + c.quote.replace("\n", "\n> "))
                st.caption(f"chunk `{c.chunk_id}`")
    if res.validation:
        with st.expander("Citation validation"):
            st.json(res.validation)
    with st.expander("Why this answer? (decision trace)"):
        st.caption(
            f"Trace `{res.trace['trace_id']}`, snapshot "
            f"`{res.trace['corpus']['source_snapshot']}`, index "
            f"`{res.trace['corpus']['index_generation']}`"
        )
        event_rows = [{
            "step": event["sequence"],
            "type": event["event_type"],
            "stage": event["stage"],
            "decision": event["decision"],
        } for event in res.trace["events"]]
        st.dataframe(pd.DataFrame(event_rows), width="stretch", hide_index=True)
        final = res.trace["final"]
        if final["abstention_reason"]:
            st.info(f"Abstention reason: `{final['abstention_reason']}`")
        st.markdown("**Scored candidate pool**")
        st.dataframe(pd.DataFrame(res.trace["pool"]), width="stretch", height=280)
        with st.expander("Serialized trace"):
            st.json(res.trace)


def page_documents():
    st.markdown('<div class="eka-section-label">Sources</div>', unsafe_allow_html=True)
    st.subheader("Approved document set")
    profile_label = st.selectbox(
        "Corpus profile", ["NASA NODIS snapshot", "Meridian test corpus"]
    )
    profile = "nasa" if profile_label.startswith("NASA") else "meridian"
    if profile == "nasa" and not index_exists("heading", root=NASA_INDEX_DIR):
        st.info(
            "The NASA source snapshot is available, but no active index generation exists. "
            "Run `python scripts/sync_and_index.py`."
        )
        return
    if profile == "meridian" and not index_exists("heading"):
        st.info(
            "The Meridian regression corpus has no heading index. Run "
            "`python scripts/build_corpus.py` and `python scripts/ingest.py`."
        )
        return
    index = get_index("heading", profile)
    counts = {}
    for c in index.chunks:
        counts[c.doc_id] = counts.get(c.doc_id, 0) + 1
    rows = [{
        "doc_id": m.doc_id, "title": m.title, "department": m.department,
        "version": m.version, "status": m.status,
        "audience": ", ".join(m.audience), "type": m.doc_type,
        "effective": m.effective_date, "source": m.source_type,
        "directive": m.directive_number, "expires": m.expiration_date,
        "retrieved": m.retrieval_timestamp,
        "hash": m.content_hash[:12] if m.content_hash else "",
        "chunks": counts.get(m.doc_id, 0),
    } for m in index.docs.values()]
    df = pd.DataFrame(rows).sort_values(["department", "doc_id"])
    st.dataframe(df, width="stretch", hide_index=True)
    st.caption(f"{len(rows)} documents, {len(index.chunks)} heading-aware chunks, "
               "non-current versions stay ingested so version handling is testable.")
    if profile == "nasa":
        st.caption(
            "Independent portfolio demonstration using public NASA NODIS sources; "
            "not affiliated with or endorsed by NASA. Verify current directives in NODIS."
        )
        lifecycle = LifecycleManager(LIFECYCLE_DIR, "nasa").state()
        with st.expander("Synchronization and indexing lifecycle"):
            st.json({
                "source_snapshot": lifecycle.get("source_snapshot"),
                "active_generation_id": lifecycle.get("active_generation_id"),
                "last_successful_at": lifecycle.get("last_successful_at"),
            })
            state_rows = list(lifecycle.get("documents", {}).values())
            if state_rows:
                st.dataframe(pd.DataFrame(state_rows), width="stretch", hide_index=True)

    st.markdown("**Inspect chunks**")
    doc_id = st.selectbox("Document", sorted(index.docs))
    for c in [c for c in index.chunks if c.doc_id == doc_id]:
        pages = f", p. {c.page_start}" if c.page_start else ""
        with st.expander(f"`{c.id}`: {c.heading or '(no heading)'}{pages}, {len(c.text)} chars"):
            st.text(c.text)


def _agg_frame(results: dict) -> pd.DataFrame:
    a = results["aggregates"]
    flat = {
        "Target doc/section Recall@5": a["retrieval"]["recall_at_5"],
        "MRR": a["retrieval"]["mrr"],
        "nDCG@5": a["retrieval"]["ndcg_at_5"],
        "Full-evidence rate": a["retrieval"]["full_evidence_rate"],
        "Deterministic correctness (0-2)": a["answers"]["avg_correctness_0_2"],
        "Perfect answers": a["answers"]["perfect_rate"],
        "Over-refusals": a["answers"]["over_refusals"],
        "Allowed-document citation precision": a["citations"]["precision"],
        "Citation completeness": a["citations"]["completeness"],
        "Citation location accuracy": a["citations"]["location_accuracy"],
        "Unsupported-answer rate": a["safety"]["unsupported_answer_rate"],
        "Median latency (ms)": a["latency_ms"]["median_total"],
        "p95 latency (ms)": a["latency_ms"]["p95_total"],
    }
    return pd.DataFrame({results["config"]["name"]: flat})


def page_evaluation():
    st.markdown('<div class="eka-section-label">Evaluation</div>', unsafe_allow_html=True)
    benchmark = st.selectbox(
        "Benchmark", ["NASA development and holdout", "Meridian test corpus"]
    )
    if benchmark.startswith("NASA"):
        page_nasa_evaluation()
        return
    st.subheader("Meridian evaluation")
    st.caption("20 labelled questions, 2 access-control checks, and 2 hard negatives. "
               "Categories: 7 direct, 5 multi-passage, 2 exact-terminology, "
               "2 ambiguous, and 4 unanswerable.")
    hosted = generator_from_env()
    use_hosted = st.checkbox(
        f"Use hosted generation ({hosted.name})" if hosted else "Use hosted generation",
        value=False, disabled=hosted is None,
        help="Hosted evaluation sends each question and retrieved evidence to the configured provider.",
    )
    generator = hosted if use_hosted else None
    col1, col2 = st.columns(2)
    progress = st.empty()

    def run(name: str):
        cfg = CONFIGS[name]
        if not index_exists(cfg.index_variant):
            st.error(
                f"Missing Meridian {cfg.index_variant} index. Run "
                "`python scripts/build_corpus.py` and `python scripts/ingest.py`."
            )
            return
        index = get_index(cfg.index_variant)
        bar = progress.progress(0.0, text=f"Running {name}…")
        run_suite(cfg, generator=generator, index=index,
                  progress=lambda i, n, qid: bar.progress(i / n, text=f"{name}: {qid}"))
        progress.empty()

    with col1:
        if st.button("Run baseline", width="stretch"):
            run("baseline")
    with col2:
        if st.button("Run improved", width="stretch"):
            run("improved")

    res_base = load_results("baseline")
    res_impr = load_results("improved")
    if not (res_base or res_impr):
        st.info("No results yet. Run a configuration above (about a minute), or use "
                "`python scripts/run_eval.py` from the terminal.")
        return

    frames = [_agg_frame(r) for r in (res_base, res_impr) if r]
    st.markdown("### Results")
    st.dataframe(pd.concat(frames, axis=1), width="stretch")

    shown = res_impr or res_base
    acc = shown["aggregates"]["access_checks"]
    ok = acc["passed"] == acc["total"] and acc["leaks"] == 0
    (st.success if ok else st.error)(
        f"Access-control checks ({shown['config']['name']}): {acc['passed']}/{acc['total']} "
        f"passed, {acc['leaks']} evidence leaks"
    )
    for srec in shown["aggregates"]["stress"]:
        st.warning(f"Stress case {srec['id']}: {srec['status']} "
                   f"(score {srec['correctness']}/2). {srec['note']}")

    if res_base and res_impr:
        with st.expander("Full comparison (markdown)"):
            st.markdown(compare(res_base, res_impr))

    st.markdown("### Inspect individual questions")
    available_configs = [r["config"]["name"] for r in (res_base, res_impr) if r]
    which = st.radio("Config", available_configs, index=len(available_configs) - 1,
                     horizontal=True)
    results = res_base if which == "baseline" else res_impr
    only_fail = st.checkbox("Failures only (score < 2)", value=True)
    for rec in results["records"]:
        if only_fail and rec["correctness"] == 2 and not rec["access_leak"]:
            continue
        badge = {2: "PASS", 1: "PARTIAL", 0: "FAIL"}[rec["correctness"]]
        leak = " [ACCESS LEAK]" if rec["access_leak"] else ""
        with st.expander(f"{badge} {rec['id']} ({rec['category']}, role={rec['role']}): "
                         f"{rec['question'][:80]}{leak}"):
            st.markdown(f"**Status:** {rec['status']}; support {rec['support']}; "
                        f"score {rec['correctness']}/2. {rec['correctness_reason']}")
            st.markdown(f"**Reference:** {rec['reference_answer']}")
            st.markdown("**System answer:**")
            st.markdown(rec["answer"])
            if rec["retrieval"]:
                st.json({"retrieval": rec["retrieval"],
                         "citations": rec["citation_metrics"]}, expanded=False)


def page_nasa_evaluation():
    st.subheader("NASA NODIS evaluation")
    st.caption(
        "The 34-question development set was used to select an evidence threshold of "
        "0.34. The 16-question holdout was run afterward and is now a regression set."
    )
    named = [
        ("Development baseline", load_results("nasa_development_baseline")),
        ("Development improved", load_results("nasa_development_improved")),
        ("Holdout", load_results("nasa_holdout_improved")),
    ]
    rows = []
    for label, result in named:
        if not result:
            continue
        aggregate = result["aggregates"]
        rows.append({
            "run": label,
            "target doc/section Recall@5": aggregate["retrieval"]["recall_at_5"],
            "MRR": aggregate["retrieval"]["mrr"],
            "full evidence": aggregate["retrieval"]["full_evidence_rate"],
            "deterministic answer correctness": aggregate["answers"]["answer_correctness"],
            "allowed-document citation precision": aggregate["citations"]["precision"],
            "citation completeness": aggregate["citations"]["completeness"],
            "citation location accuracy": aggregate["citations"]["location_accuracy"],
            "correct abstention": aggregate["safety"]["correct_abstention_rate"],
            "unsupported answer": aggregate["safety"]["unsupported_answer_rate"],
            "version accuracy": aggregate["safety"]["version_selection_accuracy"],
            "access leaks": aggregate["access_checks"]["leaks"],
            "median ms": aggregate["latency_ms"]["median_total"],
            "p95 ms": aggregate["latency_ms"]["p95_total"],
        })
    if not rows:
        st.info("Run `python scripts/run_nasa_eval.py` to create the result files.")
        return
    st.dataframe(pd.DataFrame(rows), width="stretch", hide_index=True)
    holdout = named[-1][1]
    if holdout:
        failures = [record for record in holdout["records"] if record["correctness"] < 2]
        st.markdown("**Holdout failures**")
        for record in failures:
            with st.expander(f"{record['id']}: {record['correctness_reason']}"):
                st.markdown(record["answer"])
                st.json(record["trace_summary"], expanded=False)


def main():
    st.markdown(
        '<section class="eka-hero">'
        '<div class="eka-kicker">NASA NODIS · local portfolio build</div>'
        '<h1>Search and review NASA policy directives</h1>'
        '<p>Search 18 NASA policy directives, compare active and historical versions, '
        'and inspect the passages behind every answer or refusal.</p>'
        '</section>',
        unsafe_allow_html=True,
    )
    page = st.segmented_control(
        "Workspace",
        ["Ask", "Documents", "Evaluation"],
        default="Ask",
        selection_mode="single",
        label_visibility="collapsed",
    )
    if page == "Ask":
        page_ask()
    elif page == "Documents":
        page_documents()
    else:
        page_evaluation()


main()
