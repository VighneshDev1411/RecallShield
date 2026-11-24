from dataclasses import dataclass, field
from enum import StrEnum


class Strategy(StrEnum):
    ADAPTIVE = "adaptive"
    EXACT_ONLY = "b0_exact"
    SPARSE_ONLY = "b1_sparse"
    DENSE_ONLY = "b2_dense"
    IMAGE_ONLY = "b3_image"
    FIXED_TEXT_RRF = "b4_fixed_text_rrf"
    FIXED_MULTIMODAL_RRF = "b5_fixed_multimodal_rrf"
    ADAPTIVE_NO_VERIFY = "p1_adaptive"
    ADAPTIVE_FULL = "p2_adaptive_verified"


class PlannerBranch(StrEnum):
    EXACT_IDENTIFIER = "exact_identifier"
    DESCRIPTION_ONLY = "description_only"
    PHOTO_ONLY = "photo_only"
    PHOTO_WITH_TEXT = "photo_with_text"
    RECEIPT_LINE = "receipt_line"
    FIXED_BASELINE = "fixed_baseline"


@dataclass(frozen=True, slots=True)
class ChannelPlan:
    name: str
    depth: int
    weight: float


@dataclass(frozen=True, slots=True)
class Plan:
    strategy: Strategy
    branch: PlannerBranch
    channels: tuple[ChannelPlan, ...]
    use_exact: bool
    allow_widening: bool
    verify_ranking: bool
    notes: tuple[str, ...] = field(default_factory=tuple)

    def channel(self, name: str) -> ChannelPlan | None:
        return next((c for c in self.channels if c.name == name), None)


@dataclass(frozen=True, slots=True)
class PlannerInput:
    has_text: bool
    has_image: bool
    has_confirmed_model: bool
    has_confirmed_gtin: bool
    is_receipt_line: bool = False


@dataclass(frozen=True, slots=True)
class PlannerPolicy:
    exact_sparse: tuple[int, float] = (30, 0.65)
    exact_dense: tuple[int, float] = (20, 0.35)
    description_dense: tuple[int, float] = (60, 0.70)
    description_sparse: tuple[int, float] = (40, 0.30)
    photo_vision: tuple[int, float] = (80, 1.00)
    mixed_dense: tuple[int, float] = (40, 0.30)
    mixed_sparse: tuple[int, float] = (40, 0.25)
    mixed_vision: tuple[int, float] = (60, 0.45)
    receipt_sparse: tuple[int, float] = (60, 0.55)
    receipt_dense: tuple[int, float] = (40, 0.45)
    fixed_depth: int = 60
    widen_depth: int = 150

    def as_dict(self) -> dict[str, object]:
        return {name: getattr(self, name) for name in self.__dataclass_fields__}


DEFAULT_POLICY = PlannerPolicy()


def plan_channel(name: str, setting: tuple[int, float]) -> ChannelPlan:
    return ChannelPlan(name=name, depth=setting[0], weight=setting[1])


def adaptive_plan(request: PlannerInput, policy: PlannerPolicy, strategy: Strategy) -> Plan:
    has_identifier = request.has_confirmed_model or request.has_confirmed_gtin
    verify = strategy in (Strategy.ADAPTIVE, Strategy.ADAPTIVE_FULL)
    channels: tuple[ChannelPlan, ...]
    notes: tuple[str, ...]
    if request.has_image and request.has_text:
        channels = (
            plan_channel("dense", policy.mixed_dense),
            plan_channel("sparse", policy.mixed_sparse),
            plan_channel("vision", policy.mixed_vision),
        )
        branch = PlannerBranch.PHOTO_WITH_TEXT
    elif request.has_image:
        channels = (plan_channel("vision", policy.photo_vision),)
        branch = PlannerBranch.PHOTO_ONLY
    elif has_identifier:
        channels = (plan_channel("sparse", policy.exact_sparse), plan_channel("dense", policy.exact_dense))
        branch = PlannerBranch.EXACT_IDENTIFIER
    elif request.is_receipt_line:
        channels = (
            plan_channel("sparse", policy.receipt_sparse),
            plan_channel("dense", policy.receipt_dense),
        )
        branch = PlannerBranch.RECEIPT_LINE
    else:
        channels = (
            plan_channel("dense", policy.description_dense),
            plan_channel("sparse", policy.description_sparse),
        )
        branch = PlannerBranch.DESCRIPTION_ONLY
    if branch == PlannerBranch.EXACT_IDENTIFIER and not request.has_text:
        notes = ("identifier text is used as the lexical and dense query",)
    else:
        notes = ()
    return Plan(
        strategy=strategy,
        branch=branch,
        channels=channels,
        use_exact=has_identifier,
        allow_widening=True,
        verify_ranking=verify,
        notes=notes,
    )


def baseline_plan(request: PlannerInput, policy: PlannerPolicy, strategy: Strategy) -> Plan:
    depth = policy.fixed_depth
    has_identifier = request.has_confirmed_model or request.has_confirmed_gtin
    if strategy == Strategy.EXACT_ONLY:
        channels: tuple[ChannelPlan, ...] = ()
        use_exact = True
    elif strategy == Strategy.SPARSE_ONLY:
        channels, use_exact = (ChannelPlan("sparse", depth, 1.0),), False
    elif strategy == Strategy.DENSE_ONLY:
        channels, use_exact = (ChannelPlan("dense", depth, 1.0),), False
    elif strategy == Strategy.IMAGE_ONLY:
        channels, use_exact = (ChannelPlan("vision", depth, 1.0),), False
    elif strategy == Strategy.FIXED_TEXT_RRF:
        channels, use_exact = (ChannelPlan("dense", depth, 0.5), ChannelPlan("sparse", depth, 0.5)), False
    else:
        available: list[ChannelPlan] = []
        if request.has_text or has_identifier:
            available += [ChannelPlan("dense", depth, 1.0), ChannelPlan("sparse", depth, 1.0)]
        if request.has_image:
            available.append(ChannelPlan("vision", depth, 1.0))
        channels, use_exact = tuple(available), False
    return Plan(
        strategy=strategy,
        branch=PlannerBranch.FIXED_BASELINE,
        channels=channels,
        use_exact=use_exact,
        allow_widening=False,
        verify_ranking=False,
    )


def make_plan(
    request: PlannerInput,
    strategy: Strategy = Strategy.ADAPTIVE,
    policy: PlannerPolicy = DEFAULT_POLICY,
    *,
    use_exact: bool | None = None,
    adaptive_weights: bool = True,
    allow_widening: bool | None = None,
    verify_ranking: bool | None = None,
) -> Plan:
    if strategy in (Strategy.ADAPTIVE, Strategy.ADAPTIVE_NO_VERIFY, Strategy.ADAPTIVE_FULL):
        plan = adaptive_plan(request, policy, strategy)
        channels = plan.channels
        if not adaptive_weights:
            channels = tuple(ChannelPlan(c.name, c.depth, 1.0) for c in channels)
        return Plan(
            strategy=plan.strategy,
            branch=plan.branch,
            channels=channels,
            use_exact=plan.use_exact if use_exact is None else use_exact and plan.use_exact,
            allow_widening=plan.allow_widening if allow_widening is None else allow_widening,
            verify_ranking=plan.verify_ranking if verify_ranking is None else verify_ranking,
            notes=plan.notes,
        )
    return baseline_plan(request, policy, strategy)
