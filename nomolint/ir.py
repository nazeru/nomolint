"""Nomolint IR v1. Structural schema, nominal types and closed expression language."""
from itertools import count
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Name = Annotated[str, Field(pattern=r"^[a-z][A-Za-z0-9]*$")]
Label = Annotated[str, Field(pattern=r"^[A-Z][a-zA-Z0-9]*$")]
ActionId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$")]
Atom = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_:() -]*$")]
Scalar = bool | Annotated[int, Field(ge=0, le=2147483647)]
type Expr = bool | int | str | list[Expr] | dict[Name, Expr]


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    @classmethod
    def export_schema(cls):
        """JSON Schema otherwise allows additional keys outside patternProperties."""
        schema = cls.model_json_schema()

        def close_maps(node):
            if isinstance(node, dict):
                if "patternProperties" in node:
                    node["additionalProperties"] = False
                for value in node.values():
                    close_maps(value)
            elif isinstance(node, list):
                for value in node:
                    close_maps(value)

        close_maps(schema)
        return schema


class Value(Schema):
    type: Label
    value: Expr


class Variable(Value):
    owner: Name
    storage: Literal["durable", "volatile", "channel", "monitor"]


class Source(Schema):
    action_id: ActionId
    file: Annotated[str, Field(pattern=r"^([a-z_]+/)+[a-z_]+\.py$")]
    function: Annotated[str, Field(pattern=r"^[a-zA-Z_]+(\.[a-zA-Z_]+)*$")]


class Synthetic(Schema):
    action_id: ActionId
    origin: Literal["synthetic"]


class Candidate(Schema):
    reply: Label
    pc: Name
    exchange: Name
    suppressed: Name
    condition: Expr
    hook: Source | Synthetic


class Action(Schema):
    owner: Name
    boundary: Literal["local", "commit", "result_commit", "command_commit", "replay",
                      "send", "receive", "receive_response", "reply", "await", "timeout",
                      "discard", "environment"]
    group: Label | None = None
    sources: list[Source | Synthetic]
    guards: list[Expr] = Field(min_length=1)
    updates: dict[Name, Expr]
    candidate: Candidate | None = None


class RequestSite(Schema):
    kind: Literal["pre_delivery"]
    action: Label
    condition: Expr = True
    hook: Source | Synthetic
    suppressed: Name
    timeout: Label
    pc: Name
    exchange: Name


class CrashSite(Schema):
    kind: Literal["post_commit", "between_commits", "post_receive", "post_send"]
    action: Label
    condition: Expr = True
    hook: Source | Synthetic


class Provenance(Schema):
    repository: str | None = None
    commit: str | None = None


class Model(Schema):
    version: int = Field(ge=1, le=1)
    participants: list[Name] = Field(min_length=1)
    enums: dict[Label, list[Atom]]
    records: dict[Label, dict[Name, Label]]
    sequences: dict[Label, Label]
    constants: dict[Name, Value]
    inputs: dict[Name, Scalar] = Field(default_factory=dict)
    policies: list[Name]
    variables: dict[Name, Variable] = Field(min_length=1)
    observations: list[Name] = Field(default_factory=list)
    actions: dict[Label, Action] = Field(min_length=1)
    sites: dict[Label, RequestSite | CrashSite] = Field(default_factory=dict)
    restarts: dict[Name, Source | Synthetic] = Field(default_factory=dict)
    projection: dict[Name, Value] = Field(min_length=1)
    provenance: Provenance | None = None


class Progress(Schema):
    created: Expr
    terminal: Expr


class Checks(Schema):
    invariants: dict[Label, Expr] = Field(min_length=1)
    witnesses: dict[Label, Expr]
    progress: Progress | None = None


class FaultPlan(Schema):
    rule: Literal["F1", "F2", "F3"]
    budget: int = Field(ge=0, le=2147483647)
    boundaries: list[Label]


class CombinedPlan(Schema):
    rules: list[FaultPlan] = Field(min_length=1)


class Case(Schema):
    variant: Label
    plan: Label
    inputs: dict[Name, Scalar] = Field(default_factory=dict)
    witness: Label | None = None
    violation: Label | None = None
    progress: Literal["passed", "lost_work", "livelock"] | None = None


class Suite(Schema):
    variants: dict[Label, dict[Name, bool]] = Field(min_length=1)
    plans: dict[Label, FaultPlan | CombinedPlan] = Field(min_length=1)
    cases: dict[Label, Case] = Field(default_factory=dict)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def unique(names):
    names = list(names)
    require(len(names) == len(set(names)), f"duplicate names: {names}")


class Types:
    def __init__(self, model: Model):
        self.model = model
        self.records = model.records.copy()
        self.domains = {"Bool": "BOOLEAN", "Int": "Int"}
        unique([*self.domains, *model.enums, *model.records, *model.sequences])
        for name, members in model.enums.items():
            require(members, f"empty enum {name}")
            unique(members)
            self.domains[name] = "{" + ", ".join(f'"{x}"' for x in members) + "}"
        # Declaration order for records is topological. Sequences come last.
        for name, fields in model.records.items():
            require(fields, f"empty record {name}")
            entries = [f"{k} : {self.domain(t)}" for k, t in fields.items()]
            self.domains[name] = "[" + ", ".join(entries) + "]"
        for name, item in model.sequences.items():
            self.domains[name] = f"Seq({self.domain(item)})"

    def domain(self, name):
        require(name in self.domains, f"unknown type {name}")
        return self.domains[name]

    def fields(self, name):
        require(name in self.records, f"expected record, got {name}")
        return self.records[name]

    def item(self, name):
        require(name in self.model.sequences, f"expected sequence, got {name}")
        return self.model.sequences[name]


class Expressions:
    """Check and emit in one traversal. Only names in the given scope are visible."""

    def __init__(self, types: Types, scope: dict[str, str]):
        self.types = types
        self.scope = scope
        self.locals = {}
        self.ids = count()

    def resolve(self, path):
        root, *parts = path.split(".")
        require(root in self.scope, f"unknown or inaccessible name {root}")
        typ = self.scope[root]
        for field in parts:
            fields = self.types.fields(typ)
            require(field in fields, f"unknown field {path}")
            typ = fields[field]
        return typ

    def bind(self, name, typ):
        require(isinstance(name, str) and name.isascii() and name.isalnum()
                and name[0].islower() and name not in self.scope, f"invalid binder {name}")
        child = Expressions(self.types, {**self.scope, name: typ})
        child.ids = self.ids
        child.locals = {**self.locals, name: f"{name}_{next(self.ids)}"}
        return child

    def emit(self, expr, expected):
        actual, code = self.infer(expr, expected)
        require(actual == expected, f"expected {expected}, got {actual} in {expr!r}")
        return code

    def infer(self, expr, expected=None):
        if isinstance(expr, bool):
            return "Bool", str(expr).upper()
        if isinstance(expr, int):
            require(abs(expr) <= 2147483647, "integer outside TLC range")
            return "Int", str(expr)
        if isinstance(expr, str):
            if expr.startswith("$"):
                root, dot, suffix = expr[1:].partition(".")
                return self.resolve(expr[1:]), self.locals.get(root, root) + dot + suffix
            require(expr in self.types.model.enums.get(expected, ()),
                    f"invalid {expected} literal {expr!r}")
            return expected, f'"{expr}"'
        if isinstance(expr, dict):
            fields = self.types.fields(expected)
            require(fields.keys() == expr.keys(), f"expected fields of {expected}")
            values = [f"{k} |-> {self.emit(expr[k], t)}" for k, t in fields.items()]
            return expected, "[" + ", ".join(values) + "]"
        if not expr:
            self.types.item(expected)
            return expected, "<<>>"
        op, *args = expr
        require(isinstance(op, str), "operator must be a string")
        if op in ("and", "or") and len(args) >= 2:
            sep = " /\\ " if op == "and" else " \\/ "
            return "Bool", "(" + sep.join(self.emit(a, "Bool") for a in args) + ")"
        if op == "not" and len(args) == 1:
            return "Bool", f"~({self.emit(args[0], 'Bool')})"
        if op == "if" and len(args) == 3:
            cond = self.emit(args[0], "Bool")
            typ, yes = self.infer(args[1], expected)
            no = self.emit(args[2], typ)
            return typ, f"(IF {cond} THEN {yes} ELSE {no})"
        if op == "len" and len(args) == 1:
            typ, seq = self.infer(args[0])
            self.types.item(typ)
            return "Int", f"Len({seq})"
        if op == "filter" and len(args) == 3:
            source, row, pred = args
            typ, seq = self.infer(source)
            inner = self.bind(row, self.types.item(typ))
            return typ, f"SelectSeq({seq}, LAMBDA {inner.locals[row]} : {inner.emit(pred, 'Bool')})"
        if op == "map" and len(args) == 4:
            source, row, index, body = args
            typ, seq = self.infer(source)
            inner = self.bind(row, self.types.item(typ)).bind(index, "Int")
            value = inner.emit(body, self.types.item(expected))
            row, index = inner.locals[row], inner.locals[index]
            return expected, (f"[{index} \\in DOMAIN {seq} |-> "
                              f"LET {row} == {seq}[{index}] IN {value}]")
        if len(args) == 2:
            a, b = args
            if op in ("+", "-", ">=", ">", "<=", "<", "=>"):
                t = "Bool" if op == "=>" else "Int"
                result = "Int" if op in ("+", "-") else "Bool"
                return result, f"({self.emit(a, t)} {op} {self.emit(b, t)})"
            if op in ("=", "#"):
                typ, left = self.infer(a)
                return "Bool", f"({left} {op} {self.emit(b, typ)})"
            if op == "append":
                typ, seq = self.infer(a)
                item = self.emit(b, self.types.item(typ))
                return typ, f"Append({seq}, {item})"
            if op == "concat":
                typ, seq = self.infer(a)
                self.types.item(typ)
                return typ, f"({seq} \\o {self.emit(b, typ)})"
            if op in ("unique", "exists", "sum"):
                typ, seq = self.infer(a)
                fields = self.types.fields(self.types.item(typ))
                idx = f"idx_{next(self.ids)}"
                if op == "sum":
                    require(isinstance(b, str) and fields.get(b) == "Int", f"bad sum field {b}")
                    return "Int", f"Sum_([{idx} \\in DOMAIN {seq} |-> {seq}[{idx}].{b}])"
                if op == "unique":
                    require(isinstance(b, str) and b in fields, f"unknown key {b}")
                    return "Bool", (f"(Cardinality({{{seq}[{idx}].{b} : {idx} \\in DOMAIN {seq}}})"
                                    f" = Len({seq}))")
                require(isinstance(b, dict) and b and b.keys() <= fields.keys(), "bad pattern")
                tests = " /\\ ".join(f"{seq}[{idx}].{k} = {self.emit(v, fields[k])}"
                                     for k, v in b.items())
                return "Bool", f"(\\E {idx} \\in DOMAIN {seq} : {tests})"
        raise ValueError(f"unknown operator or arity: {op}/{len(args)}")
