from evals.run_evaluation import run

def test_offline_evaluation_threshold():
    baseline = run("baseline")
    improved = run("improved")
    assert improved["task_success_rate"] >= 0.90
    assert improved["security_pass_rate"] == 1.0
