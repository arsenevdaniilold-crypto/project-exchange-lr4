"""Статическая проверка импортов и обращений к схемам по П-01 и П-02."""

import ast
import re
from importlib.util import resolve_name

from django.conf import settings
from django.core.checks import Error, register


SCHEMAS = {"accounts", "access_control", "audit", "classes", "projects", "moderation", "notifications", "reports"}
SCHEMA_OWNER = {"access_control": "access"}
INTERFACES = {
    "access": {"users", "permissions"},
    "accounts": {"directory_data", "admin_api"},
    "audit": {"service", "errors"},
    "classes": {"service"},
    "notifications": {"service"},
    "projects": {"queries", "moderation_api", "comments", "permissions"},
}
DEPENDENCIES = {
    "access": {"accounts", "audit", "notifications", "projects"},
    "accounts": {"access", "audit", "notifications"},
    "audit": {"access", "accounts", "classes", "notifications", "projects"},
    "notifications": {"access"},
    "classes": {"access", "audit"},
    "projects": {"access", "audit", "classes", "notifications"},
    "moderation": {"access", "audit", "classes", "projects", "notifications"},
    "reports": {"access", "audit", "projects", "moderation", "classes"},
}
ENUMS = {"access": {"Role"}, "accounts": {"AccountStatus", "EmailToken"},
         "notifications": {"NotificationType"}, "projects": {"ProjectStatus", "BestMark"}}
WRITES = {"create", "delete", "update", "save", "bulk_create", "bulk_update", "get_or_create",
          "update_or_create", "select_for_update", "raw"}
SQL_VERB = re.compile(r"\b(select|insert|update|delete|alter|drop|truncate|merge|create|with)\b", re.I)
SCHEMA = re.compile(r'\b(' + "|".join(sorted(SCHEMAS)) + r')"?\s*\.\s*"?\w+', re.I)


def _imports(node, package):
    if isinstance(node, ast.Import):
        for item in node.names:
            yield item.name, item.asname or item.name.split(".")[0]
    elif isinstance(node, ast.ImportFrom):
        base = node.module or ""
        if node.level:
            base = resolve_name("." * node.level + base, package)
        for item in node.names:
            yield f"{base}.{item.name}", item.asname or item.name


def violations(source, package):
    owner = package.split(".")[1]
    tree = ast.parse(source)
    foreign_models = set()
    for node in ast.walk(tree):
        for name, alias in _imports(node, package):
            parts = name.split(".")
            if parts[0] != "modules" or len(parts) < 2 or parts[1] == owner:
                continue
            target = parts[1]
            interface = parts[2] if len(parts) > 2 else ""
            if target not in DEPENDENCIES[owner]:
                yield node.lineno, "П-02", name
            elif interface == "models" and parts[-1] in ENUMS.get(target, set()):
                if parts[-1] == "EmailToken":
                    foreign_models.add(alias)
            elif owner == "reports" and interface == "models":
                foreign_models.add(alias)
            elif interface not in INTERFACES.get(target, set()):
                yield node.lineno, "П-01" if interface in {"models", "repository"} else "П-02", name

    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and SQL_VERB.search(node.value):
            sql = node.value
            verbs = {verb.lower() for verb in SQL_VERB.findall(sql)}
            for schema in SCHEMA.findall(sql):
                target = SCHEMA_OWNER.get(schema.lower(), schema.lower())
                if target != owner and not (owner == "reports" and verbs <= {"select", "with"}):
                    yield node.lineno, "П-01", schema
        if isinstance(node, ast.Attribute) and node.attr in WRITES | {"objects"}:
            if owner == "reports" and node.attr == "objects":
                continue
            if any(isinstance(child, ast.Name) and child.id in foreign_models for child in ast.walk(node.value)):
                yield node.lineno, "П-01", node.attr


@register()
def check_module_boundaries(app_configs, **kwargs):
    errors = []
    for path in (settings.BASE_DIR / "modules").rglob("*.py"):
        relative = path.relative_to(settings.BASE_DIR)
        if "migrations" in relative.parts or path.name.startswith("test") or len(relative.parts) < 3:
            continue
        package = ".".join(relative.parent.parts)
        for line, rule, detail in violations(path.read_text(encoding="utf-8-sig"), package):
            errors.append(Error(f"{rule} — недопустимое обращение к {detail}",
                                obj=f"{relative}:{line}", id="lr4.E001"))
    return errors
