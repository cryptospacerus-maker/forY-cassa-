"""Model-facing constraints and lossless formatting repairs for the V3 route."""

from copy import deepcopy

from coordinator.context import Blocked, git
from coordinator.engine import MAX_FILE_BYTES, MAX_WORK_SUMMARY
from coordinator_v2.engine import (MAX_CRITERIA, MAX_CRITERION, MAX_INSTRUCTION, MAX_REVIEW_FINDINGS,
                                   MAX_TASK_PATHS, MAX_TASKS, route)

from .cli import MAX_ANSWER


def role_contract(role, instruction, payload, schema):
    # Use the established structured-output subset. Byte counts, uniqueness and
    # dependencies between properties are enforced by the coordinator.
    schema = deepcopy(schema)
    fields = schema["properties"]
    if role == "analyst":
        task = fields["tasks"]["items"]["properties"]
        task["depends_on"]["items"] = {"type": "string", "enum": task["role"]["enum"]}
        task["mcp_category"] = {"type": "string", "enum": [""] + sorted({
            name for names in payload["mcp_categories"].values() for name in names
        })}
        instruction += (
            " В tasks включай только нужные для задачи рабочие роли: developer (Тёма) "
            "и interface (Ксю). Проверки опиши в criteria. "
            "QA назначает координатор: роль tester (Андрюха) в tasks не добавляй. "
            f"Без блокировки верни 1–{MAX_CRITERIA} непустых criteria до {MAX_CRITERION} символов "
            f"и 1–{MAX_TASKS} tasks. Для каждой роли: instruction до {MAX_INSTRUCTION} символов, "
            f"1–{MAX_TASK_PATHS} обычных текстовых файлов внутри allowed_directory. "
            "Список candidate_paths — примеры существующих файлов. Для новых файлов действуют те же ограничения. "
            "Пути не должны повторяться, пересекаться между ролями или вкладываться друг в друга. "
            "depends_on содержит только другие назначенные роли без циклов. "
            "mcp_category выбирай из списка именно своей роли или оставь пустым."
        )
    elif role in {"developer", "interface"}:
        fields["files"]["items"]["properties"]["path"] = {"type": "string", "enum": payload["allowed_paths"]}
        if payload["allowed_checks"]:
            fields["check_ids"]["items"] = {"type": "string", "enum": payload["allowed_checks"]}
        instruction += (
            " Верни хотя бы один изменяемый файл из allowed_paths, каждый путь один раз. "
            f"content — полное содержимое UTF-8 до {MAX_FILE_BYTES} байт без NUL, "
            f"summary — до {MAX_WORK_SUMMARY} символов. "
            "Если нужна проверка, укажи идентификатор из allowed_checks в check_ids один раз. "
            "Пустой список означает, что дополнительных проверок нет. Проверки запускает координатор. "
            "При доработке используй текущее содержимое файлов и весь feedback. "
            "Работа выполняется через ответ JSON. Ветки, файлы и команды запускает координатор."
        )
    elif role == "tester":
        fields["sha"] = {"type": "string", "enum": [payload["sha"]]}
        instruction += (
            " Верни точный SHA из поля sha. Используй pass, только если подтверждены все критерии, "
            "fail при дефекте, blocked, если по переданным материалам проверка невозможна. "
            f"В findings до {MAX_REVIEW_FINDINGS} символов опиши путь, ожидание, фактический результат "
            "и условия воспроизведения. checks_passed содержит реально выполненные проверки этого SHA."
        )
    return f"{instruction} Весь ответ JSON должен занимать не более {MAX_ANSWER} байт UTF-8.", schema


def plan_for_execution(answer, project, features, base):
    if answer["blocker"]:
        return answer
    items = []
    for criterion in answer["criteria"]:
        while len(criterion) > MAX_CRITERION:
            if len(items) >= MAX_CRITERIA:
                raise Blocked("Критерии плана не помещаются в разрешённое число пунктов.")
            # Split at whitespace, preserving the delimiter and every original character.
            split = next((pos for pos in range(MAX_CRITERION, 0, -1) if criterion[pos - 1].isspace()), 0)
            if not split or not criterion[:split].strip():
                raise Blocked("Критерий плана превышает лимит и не делится без потери текста.")
            items.append(criterion[:split])
            criterion = criterion[split:]
        items.append(criterion)
        if len(items) > MAX_CRITERIA:
            raise Blocked("Критерии плана не помещаются в разрешённое число пунктов.")
    if not all(item.strip() for item in items):
        raise Blocked("Критерии плана должны содержать текст.")
    plan = {**answer, "criteria": items}
    assignments, _ = route(plan, project, features)
    paths = {path for task in assignments.values() for path in task["paths"]}
    for path in sorted(paths):
        parent = path.rpartition("/")[0]
        while parent != project.source:
            if parent in paths:
                raise Blocked("Назначенные пути вложены друг в друга.")
            entry = git("ls-tree", base, "--", parent)
            if entry and not entry.startswith(b"040000 tree "):
                raise Blocked("Родительский путь назначенного файла занят.")
            parent = parent.rpartition("/")[0]
    return plan
