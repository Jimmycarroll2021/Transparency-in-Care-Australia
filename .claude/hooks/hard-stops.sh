#!/usr/bin/env bash
# PreToolUse hook on Bash: the hard stops from CLAUDE.md "Operating mode".
# It blocks (exit 2, one line on stderr) only:
#   - a manual Cloudflare Pages deploy to the production branch (previews pass)
#   - making a repository public (gh repo edit --visibility, gh repo create --public, gh api)
#   - git push --force / -f, and history rewrites (filter-repo, filter-branch)
#   - a direct push to main (changes go through a pull request so the gates run)
#   - DNS or email-routing changes through wrangler, the cf CLI or the Cloudflare API
# Everything else passes straight through. It never asks and never prompts.
# Tests: bash .claude/hooks/test_hooks.sh
exec python3 -c '
import json, os, re, shlex, subprocess, sys

PROD = {"main", "master", "production"}
WRAPPERS = {"sudo", "env", "command", "exec", "time", "nice", "timeout", "npx", "bunx", "pnpm", "dlx", "yarn"}
WRITE_VERBS = {"create", "update", "delete", "add", "remove", "enable", "disable", "import", "set", "edit", "put", "patch"}


def block(reason):
    print("Hard stop (CLAUDE.md, Operating mode): " + reason, file=sys.stderr)
    sys.exit(2)


def simple_commands(text):
    """Split a shell line into simple commands; a quoted argument stays one token."""
    text = re.sub(r"<<-?\s*([\x27\x22]?)(\w+)\1.*?\n\s*\2[ \t]*(?=\n|$)", " ", text, flags=re.S)
    lex = shlex.shlex(text, posix=True, punctuation_chars=";&|()\n")
    lex.whitespace = " \t\r"
    lex.whitespace_split = True
    lex.commenters = ""
    out, cur = [], []
    try:
        for tok in lex:
            if tok and set(tok) <= set(";&|()\n"):
                if cur:
                    out.append(cur)
                cur = []
            else:
                cur.append(tok)
    except ValueError:
        pass
    if cur:
        out.append(cur)
    return out


def program(tokens):
    """The real program of a simple command, past assignments and wrappers such as sudo or npx."""
    for i, tok in enumerate(tokens):
        if re.match(r"^[A-Za-z_][A-Za-z0-9_]*=", tok) or tok.startswith("-") or tok.isdigit():
            continue
        name = os.path.basename(tok)
        if name in WRAPPERS:
            continue
        return name, tokens[i + 1 :]
    return "", []


def current_branch(cwd):
    try:
        res = subprocess.run(
            ["git", "-C", cwd, "symbolic-ref", "--short", "HEAD"],
            capture_output=True, text=True, timeout=5,
        )
        return res.stdout.strip()
    except Exception:
        return ""


def check_git(args, cwd):
    i = 0
    while i < len(args) and args[i].startswith("-"):
        if args[i] == "-C" and i + 1 < len(args):
            cwd = os.path.join(cwd, args[i + 1])
        i += 2 if args[i] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") else 1
    if i >= len(args):
        return
    sub, rest = args[i], args[i + 1 :]
    if sub in ("filter-repo", "filter-branch"):
        block("history rewrites (git " + sub + ") are not allowed.")
    if sub != "push":
        return
    positional = []
    for tok in rest:
        if tok.startswith("--force") or tok == "--mirror":
            block("git push " + tok + " is not allowed; push a new commit instead.")
        if re.match(r"^-[A-Za-z]*f[A-Za-z]*$", tok):
            block("git push -f is not allowed; push a new commit instead.")
        if not tok.startswith("-"):
            positional.append(tok)
    refspecs = positional[1:]
    for spec in refspecs:
        if spec.startswith("+"):
            block("a forced refspec (" + spec + ") is not allowed.")
    dests = [s.split(":")[-1] for s in refspecs] or ["HEAD"]
    for dest in dests:
        if dest in ("HEAD", "@"):
            dest = current_branch(cwd)
        dest = re.sub(r"^refs/heads/", "", dest)
        if dest in ("main", "master"):
            block("no direct push to " + dest + "; open a pull request so the gates run.")


def check_gh(args):
    if args[:2] == ["repo", "edit"] and any(a.startswith("--visibility") for a in args):
        block("changing repository visibility needs the owner; log it in NEEDS_JIMMY.md.")
    if args[:2] == ["repo", "create"] and "--public" in args:
        block("creating a public repository needs the owner; log it in NEEDS_JIMMY.md.")
    if args[:1] == ["api"]:
        joined = " ".join(args).lower()
        if re.search(r"visibility=public|private=false|\x22private\x22:\s*false|\x22visibility\x22:\s*\x22public\x22", joined):
            block("making a repository public needs the owner; log it in NEEDS_JIMMY.md.")


def check_cloudflare_cli(args, cwd):
    low = [a.lower() for a in args]
    if low[:2] in (["pages", "deploy"], ["pages", "publish"]):
        branch = None
        for i, a in enumerate(low):
            if a == "--branch" and i + 1 < len(low):
                branch = low[i + 1]
            elif a.startswith("--branch="):
                branch = a.split("=", 1)[1]
        if branch is None:
            branch = current_branch(cwd)
        if branch in PROD or not branch:
            block("no manual deploy to production; merging to main deploys. Use --branch <preview-name> for a preview.")
    touches_dns = any("dns" in a for a in low)
    touches_mail = "email" in low and any("routing" in a for a in low) or any("email-routing" in a for a in low)
    if (touches_dns or touches_mail) and WRITE_VERBS & set(low):
        block("DNS and email-routing changes need the owner; log it in NEEDS_JIMMY.md.")


def check_curl(args):
    joined = " ".join(args)
    if "api.cloudflare.com" not in joined or not re.search(r"dns_records|email/routing", joined):
        return
    method = None
    for i, a in enumerate(args):
        if a in ("-X", "--request") and i + 1 < len(args):
            method = args[i + 1].upper()
        elif a.startswith("-X") and len(a) > 2:
            method = a[2:].upper()
    has_body = any(re.match(r"^(-d|--data|--data-\w+|-F|--form|--json|-T|--upload-file)", a) for a in args)
    if (method and method != "GET") or (method is None and has_body):
        block("DNS and email-routing changes need the owner; log it in NEEDS_JIMMY.md.")


def check(text, cwd, depth=0):
    for tokens in simple_commands(text):
        name, args = program(tokens)
        if name in ("bash", "sh", "zsh") and "-c" in args and depth < 3:
            idx = args.index("-c")
            if idx + 1 < len(args):
                check(args[idx + 1], cwd, depth + 1)
        elif name == "git":
            check_git(args, cwd)
        elif name == "git-filter-repo":
            block("history rewrites (git filter-repo) are not allowed.")
        elif name == "gh":
            check_gh(args)
        elif name in ("wrangler", "cf"):
            check_cloudflare_cli(args, cwd)
        elif name == "curl":
            check_curl(args)


try:
    event = json.load(sys.stdin)
except Exception:
    sys.exit(0)
if event.get("tool_name") != "Bash":
    sys.exit(0)
command = (event.get("tool_input") or {}).get("command") or ""
check(command, event.get("cwd") or os.getcwd())
sys.exit(0)
'
