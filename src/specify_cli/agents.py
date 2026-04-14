"""
Agent Command Registrar for Spec Kit

Shared infrastructure for registering commands with AI agents.
Used by both the extension system and the preset system to write
command files into agent-specific directories in the correct format.
"""

from pathlib import Path
from typing import Dict, List, Any

import platform
import re
from copy import deepcopy
import yaml


def _build_agent_configs() -> dict[str, Any]:
    from specify_cli.integrations import INTEGRATION_REGISTRY

    configs: dict[str, dict[str, Any]] = {}
    for key, integration in INTEGRATION_REGISTRY.items():
        if key == "generic":
            continue
        if integration.registrar_config:
            configs[key] = dict(integration.registrar_config)
    return configs


class CommandRegistrar:

    AGENT_CONFIGS: dict[str, dict[str, Any]] = {}
    _configs_loaded: bool = False

    def __init__(self) -> None:
        self._ensure_configs()

    def __init_subclass__(cls, **kwargs: Any) -> None:
        super().__init_subclass__(**kwargs)
        cls._ensure_configs()

    @classmethod
    def _ensure_configs(cls) -> None:
        if not cls._configs_loaded:
            try:
                cls.AGENT_CONFIGS = _build_agent_configs()
                cls._configs_loaded = True
            except ImportError:
                pass

    @staticmethod
    def parse_frontmatter(content: str) -> tuple[dict, str]:
        if not content.startswith("---"):
            return {}, content

        end_marker = content.find("---", 3)
        if end_marker == -1:
            return {}, content

        frontmatter_str = content[3:end_marker].strip()
        body = content[end_marker + 3:].strip()

        try:
            frontmatter = yaml.safe_load(frontmatter_str) or {}
        except yaml.YAMLError:
            frontmatter = {}

        return (frontmatter if isinstance(frontmatter, dict) else {}), body

    @staticmethod
    def render_frontmatter(fm: dict) -> str:
        if not fm:
            return ""
        yaml_str = yaml.dump(fm, default_flow_style=False, sort_keys=False, allow_unicode=True)
        return f"---\n{yaml_str}---\n"

    def _adjust_script_paths(self, frontmatter: dict) -> dict:
        frontmatter = deepcopy(frontmatter)

        for script_key in ("scripts", "agent_scripts"):
            scripts = frontmatter.get(script_key)
            if isinstance(scripts, dict):
                for k, v in scripts.items():
                    if isinstance(v, str):
                        scripts[k] = self.rewrite_project_relative_paths(v)
        return frontmatter

    @staticmethod
    def rewrite_project_relative_paths(text: str) -> str:
        if not isinstance(text, str) or not text:
            return text

        for old, new in (
            ("../../memory/", ".specify/memory/"),
            ("../../scripts/", ".specify/scripts/"),
            ("../../templates/", ".specify/templates/"),
        ):
            text = text.replace(old, new)

        text = re.sub(r'(^|[\s`"\'(])(?:\.?/)?memory/', r"\1.specify/memory/", text)
        text = re.sub(r'(^|[\s`"\'(])(?:\.?/)?scripts/', r"\1.specify/scripts/", text)
        text = re.sub(r'(^|[\s`"\'(])(?:\.?/)?templates/', r"\1.specify/templates/", text)

        return text.replace(".specify/.specify/", ".specify/")

    # ---------------- FIXED SECTION ----------------
    @staticmethod
    def resolve_skill_placeholders(
        agent_name: str,
        frontmatter: dict,
        body: str,
        project_root: Path
    ) -> str:

        try:
            from . import load_init_options
        except ImportError:
            return body

        scripts = frontmatter.get("scripts", {}) or {}
        agent_scripts = frontmatter.get("agent_scripts", {}) or {}

        if not isinstance(scripts, dict):
            scripts = {}
        if not isinstance(agent_scripts, dict):
            agent_scripts = {}

        init_opts = load_init_options(project_root) or {}
        script_variant = init_opts.get("script")

        fallback_order: list[str] = []

        if script_variant not in {"sh", "ps"}:
            default_variant = "ps" if platform.system().lower().startswith("win") else "sh"
            secondary_variant = "sh" if default_variant == "ps" else "ps"

            both = set(scripts) & set(agent_scripts)

            for v in (default_variant, secondary_variant):
                if v in both:
                    fallback_order.append(v)

            for v in sorted(both):
                if v not in fallback_order:
                    fallback_order.append(v)

            for v in (default_variant, secondary_variant):
                if v in scripts or v in agent_scripts:
                    if v not in fallback_order:
                        fallback_order.append(v)

            for v in list(scripts) + list(agent_scripts):
                if v not in fallback_order:
                    fallback_order.append(v)

            script_variant = fallback_order[0] if fallback_order else None

        script_command = scripts.get(script_variant)
        if not script_command:
            for v in fallback_order:
                if scripts.get(v):
                    script_command = scripts[v]
                    break

        if script_command:
            body = body.replace("{SCRIPT}", script_command.replace("{ARGS}", "$ARGUMENTS"))

        agent_script_command = agent_scripts.get(script_variant)
        if not agent_script_command:
            for v in fallback_order:
                if agent_scripts.get(v):
                    agent_script_command = agent_scripts[v]
                    break

        if agent_script_command:
            body = body.replace("{AGENT_SCRIPT}", agent_script_command.replace("{ARGS}", "$ARGUMENTS"))

        body = body.replace("{ARGS}", "$ARGUMENTS").replace("__AGENT__", agent_name)

        return CommandRegistrar.rewrite_project_relative_paths(body)
    # ---------------- END FIX ----------------

    def _convert_argument_placeholder(self, content: str, from_placeholder: str, to_placeholder: str) -> str:
        return content.replace(from_placeholder, to_placeholder)

    @staticmethod
    def _compute_output_name(agent_name: str, cmd_name: str, agent_config: Dict[str, Any]) -> str:
        if agent_config["extension"] != "/SKILL.md":
            return cmd_name

        short = cmd_name.replace("speckit.", "").replace(".", "-")
        return f"speckit-{short}"

    # ---------------- (rest of your original functions remain unchanged) ----------------