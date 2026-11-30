@echo off
rem Windows entry point for the CodeMind MCP server. Claude Code picks this file when it
rem cannot run the POSIX script of the same name (no Git Bash). The logic is in the .ps1.
powershell -NoProfile -NonInteractive -ExecutionPolicy Bypass -File "%~dp0codemind-mcp.ps1" %*
