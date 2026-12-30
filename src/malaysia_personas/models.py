"""Input contracts shared by local commands and the ten MCP tools."""
from typing import Annotated, Literal, get_args

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .dataset import Problem

Category = Literal["state", "region", "district", "city", "postcode", "country", "sex",
                   "labour_status", "education_level", "occupation", "marital_status"]
CATEGORIES = get_args(Category)
Dimension = Literal["state", "region", "district", "sex", "labour_status", "education_level",
                    "occupation", "marital_status", "age", "age_band"]
DIMENSIONS = get_args(Dimension)
NARRATIVES = ("persona", "professional_persona", "sports_persona", "arts_persona",
              "travel_persona", "culinary_persona", "cultural_background",
              "skills_and_expertise", "skills_and_expertise_list", "hobbies_and_interests",
              "hobbies_and_interests_list", "career_goals_and_ambitions")
COLUMNS = ("uuid", "age", *CATEGORIES, *NARRATIVES)
COMPACT = ("uuid", "age", "sex", "state", "district", "labour_status", "education_level", "excerpt")
Term = Annotated[str, Field(min_length=1, max_length=100)]
Match = Term | Annotated[list[Term], Field(min_length=1, max_length=32)]
Identifier = Annotated[str, Field(pattern=r"^[0-9a-f]{32}$")]
PanelName = Annotated[str, Field(pattern=r"^[a-z][a-z0-9-]{0,47}$")]
Fields = Annotated[list[Literal[*COLUMNS, "excerpt"]], Field(min_length=1, max_length=26)]


class Params(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, str_strip_whitespace=True)


class Filters(Params):
    state: Match | None = None
    region: Match | None = None
    district: Match | None = None
    city: Match | None = None
    postcode: Match | None = None
    country: Match | None = None
    sex: Match | None = None
    labour_status: Match | None = None
    education_level: Match | None = None
    occupation: Match | None = None
    marital_status: Match | None = None
    age_min: int | None = Field(None, ge=0, le=120)
    age_max: int | None = Field(None, ge=0, le=120)
    keyword: Term | None = Field(None, description="Literal substring in original Malay narrative fields.")


class Options(Params):
    field: Category | None = None
    prefix: Term | None = None
    offset: int = Field(0, ge=0, le=200_000)
    limit: int = Field(50, ge=1, le=100)


class Profiles(Params):
    fields: Fields | None = Field(None, description="UUID always included. excerpt is a short Malay extract.")


class Lookup(Profiles):
    uuid: Identifier
    full: bool = False


class Selection(Profiles):
    filters: Filters = Field(default_factory=Filters)
    count: int = Field(10, ge=1, le=50)


class Search(Selection):
    offset: int = Field(0, ge=0, le=200_000)


class Sample(Selection):
    seed: int | None = Field(None, ge=0, le=2**53 - 1)
    method: Literal["random", "stratified", "diverse"] = "random"
    by: Dimension | None = Field(None, description="Primary stratum, defaults to state for nonrandom methods.")
    secondary: Dimension | None = Field(None, description="Within-stratum diversity dimension.")


class Panel(Profiles):
    name: PanelName | None = None
    ids: list[Identifier] | None = Field(None, min_length=1, max_length=50)
    revision: str | None = Field(None, pattern="^[0-9a-f]{40}$")


class PanelList(Params):
    offset: int = Field(0, ge=0, le=10000)
    limit: int = Field(20, ge=1, le=50)


class Statistics(Params):
    filters: Filters = Field(default_factory=Filters)
    dimension: Dimension = "state"


class Comparison(Params):
    group_a: Filters
    group_b: Filters
    dimension: Dimension = "education_level"


TOOLS = {
    "dataset_info": (Params, "Check synthetic data source, revision, licence, age coverage and last verification."),
    "list_filters": (Options, "Inspect exact values and English aliases. Specify field for paged values and optional prefix."),
    "search_personas": (Search, "Find compact synthetic records in stable UUID order. AND across fields, OR within lists. Ages inclusive."),
    "get_persona": (Lookup, "Read one synthetic profile by UUID. Set full only for explicit requests for all original fields."),
    "sample_personas": (Sample, "Sample without replacement. Supply seed for replay. Stratified balances groups, diverse also covers secondary values."),
    "get_statistics": (Statistics, "Count the filtered synthetic records by dimension. Percentages describe only this dataset."),
    "create_panel": (Sample, "Form a temporary panel without saving. Return ordered IDs, revision, seed, criteria and compact profiles."),
    "get_panel": (Panel, "Read an approved named panel or supply ordered IDs plus their dataset revision. Never supply a path."),
    "list_panels": (PanelList, "List approved panel recipes and fixed panel names. Custom panels are private by default."),
    "compare_groups": (Comparison, "Compare distributions for two filter groups with counts, within-group percentages and overlap."),
}


def validate(tool, arguments):
    if tool not in TOOLS:
        raise Problem("Unknown tool.")
    try:
        return TOOLS[tool][0].model_validate(arguments)
    except ValidationError as exc:
        error = exc.errors(include_input=False, include_url=False)[0]
        # The last component for an unknown field is arbitrary caller-supplied text.
        loc = error["loc"][:-1] if error["type"] == "extra_forbidden" else error["loc"]
        fields = ".".join(str(x) for x in loc if isinstance(x, str) and x.isidentifier() and len(x) < 32)
        hint = " See list_filters for supported criteria." if "filters" in fields else ""
        raise Problem(f"Invalid {fields or 'arguments'} ({error['type']}).{hint}") from None
