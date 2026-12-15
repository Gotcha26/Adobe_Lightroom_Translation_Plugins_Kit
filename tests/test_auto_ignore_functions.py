"""Écart d'office (#51) : lecture de la fonction du plugin qui reçoit un texte.
Un argument qui ne sert qu'au journal, à une comparaison ou à rien est technique ; un doute
donne toujours « unknown » (le texte reste à vérifier).
"""

from tools.extractor.auto_ignore import FunctionIndex


def _index(files):
    return FunctionIndex({name: text.split("\n") for name, text in files.items()})


RETRY = '''function PiwigoAPI.withTokenRetry(p, label, fn)
    local status = fn()
    if not status then
        log:info("retry - " .. tostring(label) .. ": session rejected")
    end
    return status
end'''


def test_log_only_is_technical():
    v = _index({"PiwigoAPI.lua": RETRY}).verdict("PiwigoAPI.withTokenRetry", 1)
    assert (v.kind, v.why, v.file, v.line, v.function) == (
        "technical", "log", "PiwigoAPI.lua", 4, "PiwigoAPI.withTokenRetry")


def test_unused_param_is_technical():
    v = _index({"u.lua": "function utils.busy(callingFunction, display)\n"
                         "    LrDialogs.message(display)\nend"}).verdict("utils.busy", 0)
    assert (v.kind, v.why) == ("technical", "unused")


def test_comparison_only_is_technical():
    v = _index({"ui.lua": "local function visibleWhen(mode)\n"
                          "    return function(value) return value == mode end\nend"}).verdict("visibleWhen", 0, "ui.lua")
    assert (v.kind, v.why) == ("technical", "compare")


def test_ui_usage():
    index = _index({"u.lua": "function utils.handleError(logMsg, userErrorMsg)\n"
                             "    log:error(logMsg)\n"
                             "    LrDialogs.showError(userErrorMsg)\nend",
                    "v.lua": "local function sectionHeader(title)\n"
                             "    return f:static_text { title = title, font = '<system/bold>' }\nend"})
    v = index.verdict("utils.handleError", 1)
    assert (v.kind, v.file, v.line) == ("ui", "u.lua", 3)
    assert index.verdict("utils.handleError", 0).kind == "technical"
    assert index.verdict("sectionHeader", 0, "v.lua").kind == "ui"


def test_passed_to_other_function():
    index = _index({"a.lua": "function M.a(x)\n    M.b(1, x)\nend\n"
                             "function M.b(n, y)\n    log:trace(y)\nend\n"
                             "function M.c(x)\n    M.d(\"t\", x .. \"!\")\nend\n"
                             "function M.d(n, y)\n    LrDialogs.message(y)\nend"})
    assert index.verdict("M.a", 0).kind == "technical"
    assert index.verdict("M.c", 0).kind == "ui"


def test_recursion_terminates():
    assert _index({"a.lua": "function f(x) return f(x) end"}).verdict("f", 0).kind == "unknown"


def test_method_definition_shifts_rank():
    v = _index({"r.lua": "function rendition:uploadFailed(msg)\n    LrDialogs.message(msg)\nend"}
               ).verdict("rendition:uploadFailed", 0)
    assert v.kind == "ui"


def test_local_function_and_assigned_function():
    index = _index({"a.lua": "local helper = function(label)\n    log:info(label)\nend\n"
                             "M.other = function(a, label)\n    log:info(label)\nend"})
    assert index.verdict("helper", 0, "a.lua").kind == "technical"
    assert index.verdict("M.other", 1).kind == "technical"


def test_duplicate_definition_is_unknown():
    index = _index({"a.lua": "function utils.f(x)\n    log:info(x)\nend",
                    "b.lua": "function utils.f(x)\n    LrDialogs.message(x)\nend"})
    v = index.verdict("utils.f", 0)
    assert (v.kind, v.why) == ("unknown", "nodef")
    assert index.defined("utils.f") is False


def test_self_call_or_alias_is_unknown():
    index = _index({"a.lua": "function Utils.f(x)\n    log:info(x)\nend"})
    assert index.defined("Utils.f") is True
    assert (index.verdict("self:f", 0).why, index.verdict("U.f", 0).why) == ("nodef", "nodef")
    assert index.defined("string.format") is False


def test_variadic_or_missing_param_is_unknown():
    index = _index({"a.lua": "function g(...)\n    log:info(...)\nend\n"
                             "function h(a)\n    log:info(a)\nend"})
    assert index.verdict("g", 0).kind == "unknown"
    assert index.verdict("h", 3).kind == "unknown"


def test_body_with_do_block_and_strings():
    body = ('function M.show(label)\n'
            '    do\n        local x = "end"\n    end\n'
            '    repeat\n        n = n + 1\n    until n > 3\n'
            '    for i = 1, 2 do\n        log:info(i) -- end\n    end\n'
            '    LrDialogs.message(label)\n'
            'end')
    assert _index({"a.lua": body}).verdict("M.show", 0).kind == "ui"
    unterminated = 'function M.open(label)\n    if x then\n        log:info(label)\n    end\n'
    assert _index({"a.lua": unterminated}).verdict("M.open", 0).kind == "unknown"


def test_reassigned_param_is_unknown():
    index = _index({"a.lua": 'function M.r(label)\n    label = label .. "!"\n    log:info(label)\nend\n'
                             'function M.s(label)\n    local label = "x"\n    log:info(label)\nend'})
    assert index.verdict("M.r", 0).kind == "unknown"
    assert index.verdict("M.s", 0).kind == "unknown"


def test_multiline_log_is_log():
    # Appel de log ouvert sur deux lignes : log_call_spans le suit (ruling du plan)
    index = _index({"a.lua": 'function M.m(label)\n    log:info("retry - " ..\n        label)\nend'})
    v = index.verdict("M.m", 0)
    assert (v.kind, v.why, v.line) == ("technical", "log", 3)


# --- Relecture finale ------------------------------------------------------------

def test_local_definition_only_for_its_own_file():
    index = _index({"A.lua": "local function notify(msg)\n    log:info(msg)\nend",
                    "B.lua": "local notify = require 'Notifier'.show\nnotify('Upload finished')"})
    assert index.verdict("notify", 0, "A.lua").kind == "technical"
    assert index.verdict("notify", 0, "B.lua").kind == "unknown"
    assert index.defined("notify", "B.lua") is False


def test_table_field_function_is_not_a_definition():
    index = _index({"A.lua": "local handlers = {\n    onError = function(msg)\n        log:info(msg)\n    end,\n}"})
    assert index.verdict("onError", 0, "A.lua").why == "nodef"


def test_continued_string_makes_body_unknown():
    body = ('function M.show(label)\n    local s = "first line \\\n'
            'and the end"\n    LrDialogs.message(label)\nend')
    assert _index({"a.lua": body}).verdict("M.show", 0).kind == "unknown"


def test_method_print_is_not_a_log():
    index = _index({"a.lua": "function M.say(label)\n    UI.print(label)\nend"})
    assert index.verdict("M.say", 0).kind == "unknown"


def test_method_call_on_expression_is_not_a_plugin_function():
    index = _index({"a.lua": 'function format(x)\n    log:info(x)\nend\n'
                             'function M.f(label)\n    local s = ("%s"):format(label)\nend'})
    assert index.verdict("M.f", 0).kind == "unknown"


def test_http_parameter_is_not_ui():
    # { name = "image_order", value = x } est un paramètre de requête, pas un champ affiché
    index = _index({"a.lua": 'function M.setOrder(p, id, order)\n'
                             '    local params = {\n'
                             '        { name = "image_order", value = tostring(order) },\n'
                             '    }\n    return LrHttp.postMultipart(p.url, params)\nend'})
    assert index.verdict("M.setOrder", 2).kind != "ui"
