"""Model-facing constraints and lossless formatting repairs for the V3 route."""

from copy import deepcopy

from coordinator.context import Blocked, git
from coordinator.engine import MAX_FILE_BYTES, MAX_WORK_SUMMARY
from coordinator_v2.engine import (MAX_CRITERIA, MAX_CRITERION, MAX_INSTRUCTION, MAX_REVIEW_FINDINGS,
                                   MAX_TASK_PATHS, MAX_TASKS, route)

from .app_auth import REPO
from .cli import MAX_ANSWER


TASK_WRITE_SCOPES = {
    (REPO.lower(), 18): ("coordinator_v2/demo/app/store.py", "coordinator_v2/demo/app/client.js"),
}


def task_write_scope(spec):
    return TASK_WRITE_SCOPES.get((spec["repo"].lower(), spec["issue"]))


def check_write_scope(paths, allowed_paths):
    if allowed_paths is not None and not set(paths).issubset(allowed_paths):
        raise Blocked("Изменение выходит за разрешённый список файлов задачи.")


def role_contract(role, instruction, payload, schema):
    # Byte counts, uniqueness and dependencies between properties are enforced by the coordinator.
    schema = deepcopy(schema)
    fields = schema["properties"]
    if role == "analyst":
        task = fields["tasks"]["items"]["properties"]
        task["depends_on"]["items"] = {"type": "string", "enum": task["role"]["enum"]}
        task["mcp_category"] = {"type": "string", "enum": [""] + sorted({
            name for names in payload["mcp_categories"].values() for name in names
        })}
        allowed_paths = payload.get("allowed_paths")
        if allowed_paths is not None:
            task["paths"]["items"] = {"type": "string", "enum": list(allowed_paths)}
            path_instruction = "Используй только точные пути из allowed_paths. Создавать другие файлы нельзя. "
        else:
            path_instruction = "Список candidate_paths — примеры существующих файлов. Для новых файлов действуют те же ограничения. "
        instruction += (
            " В tasks включай только нужные для задачи рабочие роли: developer (Тёма) "
            "и interface (Ксю). Проверки опиши в criteria. "
            "QA назначает координатор: роль tester (Андрюха) в tasks не добавляй. "
            "В criteria включай проверяемое поведение продукта; условия допуска, окна и расходов ведёт оператор. "
            f"Без блокировки верни 1–{MAX_CRITERIA} непустых criteria до {MAX_CRITERION} символов "
            f"и 1–{MAX_TASKS} tasks. Для каждой роли: instruction до {MAX_INSTRUCTION} символов, "
            f"1–{MAX_TASK_PATHS} обычных текстовых файлов внутри allowed_directory. "
            f"{path_instruction}"
            "Пути не должны повторяться, пересекаться между ролями или вкладываться друг в друга. "
            "depends_on содержит только другие назначенные роли без циклов. "
            "mcp_category выбирай из списка именно своей роли или оставь пустым."
        )
    elif role in {"developer", "interface"}:
        fields["files"]["items"]["properties"]["path"] = {"type": "string", "enum": payload["allowed_paths"]}
        if payload["allowed_checks"]:
            fields["check_ids"]["items"] = {"type": "string", "enum": payload["allowed_checks"]}
            check_instruction = "Если нужна проверка, укажи её идентификатор из allowed_checks в check_ids один раз. "
        else:
            fields["check_ids"]["maxItems"] = 0
            check_instruction = "allowed_checks пуст. Верни check_ids: []. "
        instruction += (
            " Верни хотя бы один изменяемый файл из allowed_paths, каждый путь один раз. "
            f"content — полное содержимое UTF-8 до {MAX_FILE_BYTES} байт без NUL, "
            f"summary — до {MAX_WORK_SUMMARY} символов. "
            f"{check_instruction}"
            "Проверки запускает координатор. "
            "При доработке используй текущее содержимое файлов и весь feedback. "
        )
    elif role == "tester":
        fields["sha"] = {"type": "string", "enum": [payload["sha"]]}
        instruction += (
            " Верни точный SHA из поля sha. Используй pass, только если подтверждены все критерии, "
            "fail при дефекте, blocked, если по переданным материалам проверка невозможна. "
            f"В findings до {MAX_REVIEW_FINDINGS} символов опиши путь, ожидание, фактический результат "
            "и условия воспроизведения. В qa_evidence координатор передаёт результаты проверок "
            "на этом SHA: идентификатор, статус, код выхода, размер и SHA-256 вывода. "
            "qa_image — закреплённый образ проверок. Используй эти записи как доказательства выполнения. "
            "Оцени соответствие кода критериям отдельно. Условия окна и расходов контролирует оператор."
        )
    return f"{instruction} Весь ответ JSON должен занимать не более {MAX_ANSWER} байт UTF-8.", schema


def plan_for_execution(answer, project, features, base, allowed_paths=None):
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
    check_write_scope(paths, allowed_paths)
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
