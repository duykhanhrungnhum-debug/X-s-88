from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]


def test_scheduled_and_manual_runs_share_the_single_supabase_collector():
    workflow = (ROOT / ".github" / "workflows" / "collect-results.yml").read_text(encoding="utf-8")
    assert "schedule:" in workflow
    assert 'timezone: "Asia/Ho_Chi_Minh"' in workflow
    assert "workflow_dispatch:" in workflow
    assert "/functions/v1/xoso88-collector" in workflow
    assert "SUPABASE_SERVICE_ROLE_KEY" in workflow
    assert "python -m scraper.collect_live" not in workflow
    assert "python -m scraper.daily_live" not in workflow


def test_collector_workflow_does_not_need_a_separate_github_token():
    workflow = (ROOT / ".github" / "workflows" / "collect-results.yml").read_text(encoding="utf-8")
    assert "github_actions_token" not in workflow
    assert "secrets.SUPABASE_SERVICE_ROLE_KEY" in workflow
