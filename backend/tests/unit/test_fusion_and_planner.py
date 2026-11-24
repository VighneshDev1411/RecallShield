import pytest

from app.retrieval.fusion import (
    ChannelHit,
    assemble_ranking,
    normalize_weights,
    products_from_images,
    rank_channel,
    weighted_rrf,
)
from app.retrieval.planner import PlannerBranch, PlannerInput, Strategy, make_plan


def hits(*pairs: tuple[str, float]) -> list[ChannelHit]:
    return [ChannelHit(product_id=pid, score=score) for pid, score in pairs]


def test_specification_worked_example_scores_and_order():
    dense = hits(("A", 0.9), ("C", 0.8), ("B", 0.7))
    sparse = hits(("B", 9.0), ("X", 8.0), ("Y", 7.0), ("A", 6.0))
    fused = weighted_rrf({"dense": dense, "sparse": sparse}, {"dense": 0.7, "sparse": 0.3})
    assert fused["A"].fusion_score == pytest.approx(0.7 / 61 + 0.3 / 64, abs=1e-9)
    assert fused["B"].fusion_score == pytest.approx(0.7 / 63 + 0.3 / 61, abs=1e-9)
    assert fused["C"].fusion_score == pytest.approx(0.7 / 62, abs=1e-9)
    order = [c.product_id for c in assemble_ranking({k: fused[k] for k in "ABC"}, {})]
    assert order == ["A", "B", "C"]
    assert round(fused["A"].fusion_score, 5) == 0.01616
    assert round(fused["B"].fusion_score, 5) == 0.01603
    assert round(fused["C"].fusion_score, 5) == 0.01129


def test_absent_channel_contributes_zero_and_no_fabricated_rank():
    fused = weighted_rrf({"dense": hits(("A", 1.0)), "sparse": hits(("B", 1.0))}, {"dense": 0.5, "sparse": 0.5})
    assert "sparse" not in fused["A"].channel_ranks
    assert fused["A"].channel_ranks == {"dense": 1}


def test_equal_scores_break_ties_by_product_id():
    ranked = rank_channel(hits(("b", 1.0), ("a", 1.0), ("c", 2.0)))
    assert [(rank, h.product_id) for rank, h in ranked] == [(1, "c"), (2, "a"), (3, "b")]


def test_duplicate_hits_in_channel_keep_best_score():
    ranked = rank_channel(hits(("a", 0.2), ("a", 0.9), ("b", 0.5)))
    assert [h.product_id for _, h in ranked] == ["a", "b"]


def test_weights_renormalize_over_surviving_channels():
    assert normalize_weights({"dense": 0.3, "sparse": 0.25, "vision": 0.45}, ["dense", "vision"]) == pytest.approx(
        {"dense": 0.4, "vision": 0.6}
    )


def test_zero_weights_fall_back_to_uniform():
    assert normalize_weights({"dense": 0.0}, ["dense", "sparse"]) == {"dense": 0.5, "sparse": 0.5}


def test_images_convert_to_products_using_maximum_similarity():
    converted = products_from_images(
        [
            ChannelHit("p1", 0.5, evidence_id="i1"),
            ChannelHit("p1", 0.8, evidence_id="i2"),
            ChannelHit("p2", 0.6, evidence_id="i3"),
        ]
    )
    by_product = {h.product_id: h for h in converted}
    assert by_product["p1"].score == 0.8
    assert by_product["p1"].evidence_id == "i2"


def test_strict_exact_candidates_outrank_visually_similar_conflict():
    fused = weighted_rrf({"vision": hits(("similar", 0.99), ("exact", 0.2))}, {"vision": 1.0})
    ranked = assemble_ranking(fused, {"exact": "strict"}, conflicts={"similar"})
    assert [c.product_id for c in ranked] == ["exact", "similar"]
    assert ranked[0].tier == 0
    assert ranked[1].tier == 3


def test_exact_candidate_without_vector_hit_is_included_with_zero_fusion():
    ranked = assemble_ranking({}, {"only-exact": "strict"})
    assert ranked[0].product_id == "only-exact"
    assert ranked[0].fusion_score == 0.0
    assert ranked[0].channel_ranks == {}


def test_relaxed_exact_is_not_promoted_above_semantic_order():
    fused = weighted_rrf({"dense": hits(("a", 0.9), ("b", 0.8))}, {"dense": 1.0})
    ranked = assemble_ranking(fused, {"b": "relaxed"})
    assert [c.product_id for c in ranked] == ["a", "b"]


@pytest.mark.parametrize(
    ("request_input", "branch", "channels"),
    [
        (
            PlannerInput(True, False, True, False),
            PlannerBranch.EXACT_IDENTIFIER,
            [("sparse", 30, 0.65), ("dense", 20, 0.35)],
        ),
        (
            PlannerInput(True, False, False, False),
            PlannerBranch.DESCRIPTION_ONLY,
            [("dense", 60, 0.70), ("sparse", 40, 0.30)],
        ),
        (PlannerInput(False, True, False, False), PlannerBranch.PHOTO_ONLY, [("vision", 80, 1.0)]),
        (
            PlannerInput(True, True, False, False),
            PlannerBranch.PHOTO_WITH_TEXT,
            [("dense", 40, 0.30), ("sparse", 40, 0.25), ("vision", 60, 0.45)],
        ),
        (
            PlannerInput(True, False, False, False, True),
            PlannerBranch.RECEIPT_LINE,
            [("sparse", 60, 0.55), ("dense", 40, 0.45)],
        ),
    ],
)
def test_adaptive_planner_seed_policy_matches_specification(request_input, branch, channels):
    plan = make_plan(request_input)
    assert plan.branch == branch
    assert [(c.name, c.depth, c.weight) for c in plan.channels] == channels


def test_photo_only_uses_exact_only_when_identifier_confirmed():
    assert not make_plan(PlannerInput(False, True, False, False)).use_exact
    assert make_plan(PlannerInput(False, True, True, False)).use_exact


def test_baseline_strategies_disable_widening_and_verification():
    for strategy in (Strategy.SPARSE_ONLY, Strategy.DENSE_ONLY, Strategy.FIXED_TEXT_RRF):
        plan = make_plan(PlannerInput(True, False, False, False), strategy)
        assert not plan.allow_widening
        assert not plan.verify_ranking
        assert not plan.use_exact


def test_fixed_multimodal_runs_only_available_channels():
    plan = make_plan(PlannerInput(True, False, False, False), Strategy.FIXED_MULTIMODAL_RRF)
    assert {c.name for c in plan.channels} == {"dense", "sparse"}


def test_ablation_can_remove_exact_union_and_adaptive_weights():
    plan = make_plan(
        PlannerInput(True, False, True, False), Strategy.ADAPTIVE_FULL, use_exact=False, adaptive_weights=False
    )
    assert not plan.use_exact
    assert {c.weight for c in plan.channels} == {1.0}


def test_p1_does_not_verify_rank_but_p2_does():
    request_input = PlannerInput(True, False, True, False)
    assert not make_plan(request_input, Strategy.ADAPTIVE_NO_VERIFY).verify_ranking
    assert make_plan(request_input, Strategy.ADAPTIVE_FULL).verify_ranking
