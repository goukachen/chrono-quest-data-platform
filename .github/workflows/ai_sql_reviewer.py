import os
from pathlib import Path
from google import genai

def main():
    diff_path = Path("pr_diff.txt")
    if not diff_path.exists() or not diff_path.read_text(encoding="utf-8").strip():
        print("No SQL or YAML changes detected. Skipping AI review.")
        return

    diff_content = diff_path.read_text(encoding="utf-8")
    agents_md = Path("AGENTS.md").read_text(encoding="utf-8") if Path("AGENTS.md").exists() else ""

    prompt = f"""
你是一位资深 Google Cloud 数据架构师。请严格对照以下项目治理规范（AGENTS.md），审查本次 Pull Request 中的 dbt SQL/YAML 变更。

### 项目治理规范 (AGENTS.md)
{agents_md}

### 本次 PR 代码变更 (Git Diff)
```diff
{diff_content[:25000]}