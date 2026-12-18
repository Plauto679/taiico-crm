import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from datetime import date, datetime, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from adapters.metlife_gmm_portal import DocumentsPending, MetLifeGmmPortalAdapter, MetLifeGmmPortalResult
from jobs import run_renewal_agent as job
from services import renovaciones
from services.metlife_renewal_outcomes import (
    EMPTY_MESSAGE, ERROR, LABELS, MANUAL, MISSING, PENDING, SENT, due_for_retry, save_outcome, search_outcome,
)


def test_only_explicit_empty_message_can_schedule_retry():
    adapter = MetLifeGmmPortalAdapter()
    page = MagicMock()
    page.locator.return_value.first.wait_for.side_effect = TimeoutError()
    with pytest.raises(TimeoutError):
        adapter.select_document_checkboxes(page)
    page.get_by_text.assert_not_called()


def test_empty_table_never_clicks_download():
    adapter = MetLifeGmmPortalAdapter()
    page = MagicMock()
    page.get_by_text.return_value.first.is_visible.return_value = True
    page.locator.return_value.count.side_effect = [0, 1, 0]
    with pytest.raises(DocumentsPending):
        adapter.download_documents(page, MagicMock())
    page.get_by_text.assert_called_once_with(EMPTY_MESSAGE, exact=True)
    page.expect_download.assert_not_called()


def test_search_results_distinguish_missing_ambiguous_and_technical():
    def classify(*errors):
        return search_outcome({"steps": [{"status":"failed", "error_message":msg} for msg in errors]})
    assert classify("produjo 0 coincidencias exactas", "found 0 matches") == MISSING
    assert classify("found 2 matches", "found 0 matches") == MANUAL
    assert classify("found 0 matches", "Timeout 60000ms exceeded") == ERROR
    assert classify("found 0 matches", "checkbox") == ERROR


def test_pending_survives_refresh_and_cannot_run_twice_same_day():
    task = SimpleNamespace(normalized_payload={"collection_check":{"status":"completed"}},rfc=None)
    today = date(2026,12,31)
    save_outcome(task, PENDING, today)
    db = MagicMock()
    db.query.return_value.filter.return_value.first.return_value = task
    renovaciones.upsert_retrieval_task(db, dict(insurer_id="metlife", product_branch="GMM",
        policy_number="test", renewal_deadline=today, normalized_payload={"agent_code":"demo"}))
    assert task.normalized_payload["collection_check"]["status"] == "completed"
    assert not due_for_retry(task, today)
    assert due_for_retry(task, today + timedelta(days=1))
    save_outcome(task, SENT, today + timedelta(days=1))
    assert "retry_on" not in task.normalized_payload["renewal_outcome"]


def test_agent_skips_collection_fallback_and_does_not_increment_failure():
    task = SimpleNamespace(id="test", policy_number="123", rfc="", client_name="Test", original_policy_number=None,
        renewal_deadline=date(2026,12,31),attempt_count=1,normalized_payload={})
    batch = SimpleNamespace(processed_count=0, succeeded_count=0, failed_count=0, escalated_count=0)
    db = MagicMock()
    db.get.side_effect = [task,batch]
    def result(status):
        return MetLifeGmmPortalResult(status,task.id,task.policy_number,"",[])
    with patch.object(job,'update_task_attempt',return_value=task), patch.object(job,'SessionLocal',return_value=db), \
         patch.object(job,'MetLifeGmmOldPortalAdapter') as old, patch.object(job,'MetLifeGmmPortalAdapter') as new, \
         patch.object(job,'local_now',return_value=datetime(2026,12,31,23,59)), \
         patch.object(job,'check_metlife_gmm_collection') as check, patch.object(job,'send_renewal_email_once') as send:
        old.return_value.run.return_value=result('failed')
        new.return_value.run.return_value=result(PENDING)
        item, failure = job.process_one("run",task.id)
    assert not failure and item["outcome"] == PENDING and item["retry_on"] == "2027-01-01"
    assert batch.processed_count == 1 and batch.failed_count == batch.succeeded_count == 0
    assert task.last_error is None and task.status == 'queued'
    check.assert_not_called()
    send.assert_not_called()


def test_closing_report_counts_separate_outcomes():
    run = SimpleNamespace(id="r", selected_count=5,succeeded_count=1,failed_count=1,metadata_json={})
    db = MagicMock()
    db.get.return_value = run
    results = [dict(policy="123",client="Test",status="completed" if code==SENT else code,outcome=code) for code in LABELS]
    with patch.object(job,"SessionLocal",return_value=db), patch.object(job,"send_internal_renewal_email") as send:
        summary = job.finish_run("r",results,aborted=False,process_date=date.today())
    assert summary["failed"] == 1
    for code, label in LABELS.items():
        assert summary["outcome_counts"][code] == 1
        assert f"{label}: 1" in send.call_args.kwargs["body"]


def test_real_queue_excludes_today_and_retries_tomorrow_without_duplicate_delivery():
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from database import Base, PolicyDocumentRetrievalRun, PolicyDocumentRetrievalTask, AgentAction
    engine = create_engine('sqlite://')
    Base.metadata.create_all(engine)
    sessions = sessionmaker(bind=engine)
    today = date(2026, 12, 15)
    tomorrow = today + timedelta(days=1)
    with sessions() as db:
        db.add(PolicyDocumentRetrievalRun(id='batch',adapter_name='test',selected_count=1))
        db.add(PolicyDocumentRetrievalTask(id='q',insurer_id='metlife',product_branch='GMM',
            policy_number='TEST',renewal_deadline=tomorrow,source_name='test',source_row_hash='test',source_payload={},
            normalized_payload={},status='in_progress'))
        db.commit()
    with patch.object(job,'SessionLocal',sessions):
        job.persist_result('batch','q',{},retrieval_succeeded=False,delivery_succeeded=False,
                           outcome=PENDING,outcome_date=today)
        assert not job.selected_tasks(tomorrow,process_date=today)
        assert [t.id for t in job.selected_tasks(tomorrow,process_date=tomorrow)] == ['q']
        with sessions() as db:
            db.add(AgentAction(agent_name='renewal_agent',action_type='renewal_delivery',
                               status='completed',input_payload={'task_id':'q'}))
            db.commit()
        assert not job.selected_tasks(tomorrow,process_date=tomorrow)
