from harness.session import harness_session_id


def test_harness_session_ids_are_stable_and_role_scoped() -> None:
    main = harness_session_id(run_id="run/1", task_name="fix git", role="main")
    review = harness_session_id(run_id="run/1", task_name="fix git", role="review")
    fix = harness_session_id(run_id="run/1", task_name="fix git", role="fix", pass_index=2)

    assert main == "harness:run-1:fix-git:main"
    assert review == "harness:run-1:fix-git:review"
    assert fix == "harness:run-1:fix-git:fix:2"
    assert len({main, review, fix}) == 3
