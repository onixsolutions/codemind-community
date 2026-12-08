"""The command lines printed by ``codemind trace`` to start a Java backend with the agent.

Each start method has its own quoting rules, and paths with spaces must survive all of them:

* a POSIX shell (``sh``, ``bash``, ``zsh``): each argument in single quotes (``shlex.quote``);
* Windows PowerShell: each argument in single quotes, a ``'`` written twice. Quoting the
  whole ``-D...`` argument also avoids PowerShell splitting ``-Dname.with.dots=value``;
* Windows ``cmd``: each argument in double quotes;
* Maven ``spring-boot:run``: the JVM options go in one property, ``spring-boot.run.jvmArguments``,
  which the Spring Boot plugin splits itself and where a value with spaces is quoted again;
* Gradle ``bootRun`` has no command-line option for JVM options, so the build file is changed
  (shown, not done), or the jar the build makes is run.
"""

from __future__ import annotations

import shlex
from pathlib import Path

AGENT_OPTION = "-javaagent:"
SETTINGS_OPTION = "-Dotel.javaagent.configuration-file="


def jvm_options(jar: str, settings: str) -> list[str]:
    """The two JVM options, unquoted."""
    return [AGENT_OPTION + jar, SETTINGS_OPTION + settings]


def _inner(value: str) -> str:
    """A value inside the Maven property, quoted for the Spring Boot plugin's own splitting."""
    if not any(c in value for c in " \t'\""):
        return value
    return f'"{value}"' if '"' not in value else f"'{value}'"


def _inner_windows(value: str) -> str:
    """As :func:`_inner`, but with single quotes, which pass through ``cmd`` and PowerShell
    unchanged inside a double-quoted argument."""
    return f"'{value}'" if any(c in value for c in " \t") else value


def maven_property(jar: str, settings: str, windows: bool = False) -> str:
    q = _inner_windows if windows else _inner
    return f"-Dspring-boot.run.jvmArguments={AGENT_OPTION}{q(jar)} {SETTINGS_OPTION}{q(settings)}"


def _posix(arg: str) -> str:
    return shlex.quote(arg)


def _powershell(arg: str) -> str:
    if arg and all(c.isalnum() or c in "-_.:/\\=" for c in arg) and not arg.startswith("-D"):
        return arg
    return "'" + arg.replace("'", "''") + "'"


def _cmd(arg: str) -> str:
    if arg and all(c.isalnum() or c in "-_.:/\\=" for c in arg):
        return arg
    return '"' + arg.replace('"', '""') + '"'


def _groovy(text: str) -> str:
    return "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"


def _kotlin(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"').replace("$", "\\$") + '"'


def start_commands(jar: str, settings: str, shell: str, project_root: Path | None = None) -> list[tuple[str, str]]:
    """``(label, text)`` pairs to print, for *shell* ``posix``, ``powershell`` or ``cmd``.

    The Maven and Gradle lines use the project's wrapper (``mvnw``, ``gradlew``) when it has one.
    """
    quote = {"posix": _posix, "powershell": _powershell, "cmd": _cmd}[shell]
    windows = shell != "posix"
    root = project_root or Path(".")
    has_mvnw = (root / "mvnw").exists() or (root / "mvnw.cmd").exists()
    has_gradlew = (root / "gradlew").exists() or (root / "gradlew.bat").exists()
    if windows:
        mvn = ".\\mvnw.cmd" if has_mvnw and shell == "powershell" else ("mvnw.cmd" if has_mvnw else "mvn")
        gradle = ".\\gradlew.bat" if has_gradlew and shell == "powershell" else ("gradlew.bat" if has_gradlew else "gradle")
    else:
        mvn = "./mvnw" if has_mvnw else "mvn"
        gradle = "./gradlew" if has_gradlew else "gradle"
    options = jvm_options(jar, settings)
    java = " ".join(["java", *map(quote, options), "-jar", "your-app.jar"])
    maven = f"{mvn} spring-boot:run {quote(maven_property(jar, settings, windows))}"
    groovy = "bootRun { jvmArgs(" + ", ".join(map(_groovy, options)) + ") }"
    kotlin = 'tasks.named<org.springframework.boot.gradle.tasks.run.BootRun>("bootRun") { jvmArgs(' + \
        ", ".join(map(_kotlin, options)) + ") }"
    return [
        ("A jar", java),
        ("Maven", maven),
        ("Gradle", f"{gradle} bootJar, then the jar line above with the jar from build/libs; "
                   f"or add to build.gradle: {groovy}   (build.gradle.kts: {kotlin})"),
        ("An IDE or another launcher: add these JVM options", " ".join(map(quote, options))),
    ]
