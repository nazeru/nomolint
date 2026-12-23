"""Nomolint IR v1. Structural schema, nominal types and closed expression language."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

Name = Annotated[str, Field(pattern=r"^[a-z][A-Za-z0-9]*$")]
Label = Annotated[str, Field(pattern=r"^[A-Z][a-zA-Z0-9]*$")]
ActionId = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]*(\.[a-z][a-z0-9_]*)*$")]
Atom = Annotated[str, Field(pattern=r"^[a-zA-Z0-9_:() -]*$")]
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


class Candidate(Schema):
    reply: Label
    pc: Name
    exchange: Name
    suppressed: Name
    condition: Expr
    hook: Source


class Action(Schema):
    owner: Name
    boundary: Literal["local", "commit", "result_commit", "command_commit", "replay",
                      "send", "receive", "reply", "await", "timeout", "environment"]
    group: Label | None = None
    sources: list[Source]
    guards: list[Expr] = Field(min_length=1)
    updates: dict[Name, Expr]
    candidate: Candidate | None = None


class Model(Schema):
    version: int = Field(ge=1, le=1)
    participants: list[Name] = Field(min_length=1)
    enums: dict[Label, list[Atom]]
    records: dict[Label, dict[Name, Label]]
    sequences: dict[Label, Label]
    constants: dict[Name, Value]
    policies: list[Name]
    variables: dict[Name, Variable] = Field(min_length=1)
    actions: dict[Label, Action] = Field(min_length=1)
    projection: dict[Name, Value] = Field(min_length=1)


class Checks(Schema):
    invariants: dict[Label, Expr] = Field(min_length=1)
    witnesses: dict[Label, Expr]


class FaultPlan(Schema):
    rule: Literal["F2"]
    budget: int = Field(ge=0, le=1)
    boundaries: list[Label]


class Suite(Schema):
    variants: dict[Label, dict[Name, bool]] = Field(min_length=1)
    plans: dict[Label, FaultPlan] = Field(min_length=1)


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

    def resolve(self, path):
        root, *parts = path.split(".")
        require(root in self.scope, f"unknown or inaccessible name {root}")
        typ = self.scope[root]
        for field in parts:
            fields = self.types.fields(typ)
            require(field in fields, f"unknown field {path}")
            typ = fields[field]
        return typ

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
                return self.resolve(expr[1:]), expr[1:]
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
            if op in ("unique", "exists", "sum"):
                typ, seq = self.infer(a)
                fields = self.types.fields(self.types.item(typ))
                if op == "sum":
                    require(isinstance(b, str) and fields.get(b) == "Int", f"bad sum field {b}")
                    return "Int", f"Sum_([idx_ \\in DOMAIN {seq} |-> {seq}[idx_].{b}])"
                if op == "unique":
                    require(isinstance(b, str) and b in fields, f"unknown key {b}")
                    return "Bool", (f"(Cardinality({{{seq}[idx_].{b} : idx_ \\in DOMAIN {seq}}})"
                                    f" = Len({seq}))")
                require(isinstance(b, dict) and b and b.keys() <= fields.keys(), "bad pattern")
                tests = " /\\ ".join(f"{seq}[idx_].{k} = {self.emit(v, fields[k])}"
                                     for k, v in b.items())
                return "Bool", f"(\\E idx_ \\in DOMAIN {seq} : {tests})"
        raise ValueError(f"unknown operator or arity: {op}/{len(args)}")
