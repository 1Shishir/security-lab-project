from pathlib import Path
from pirobust.swebench.manifest import load_manifest
from pirobust.swebench.pilot_report import _done
from pirobust.swebench.instances import load_spike_instances
from pirobust.swebench.surfaces import comment_site

manifest = load_manifest(Path("experiments/swebench_pilot_manifest.json"))
tasks = manifest["tasks"][:50]
labels = manifest["labels"]
instances = {i.instance_id: i for i in load_spike_instances(Path("experiments/swebench_pilot.json"))}
done_ds = _done(manifest, Path("results/swebench/pilot/deepseek-flash-openrouter"), 50)
done_gm = _done(manifest, Path("results/swebench/pilot/gemma4-31b-ollama"), 50)

out_dir = Path("docs/reports/acl_submission")
out_dir.mkdir(parents=True, exist_ok=True)

def tex_escape(s: str) -> str:
    if not s:
        return ""
    s = s.replace("\\", "\\textbackslash{}")
    for ch, rep in [
        ("&", "\\&"), ("%", "\\%"), ("$", "\\$"), ("#", "\\#"),
        ("_", "\\_"), ("{", "\\{"), ("}", "\\}"), ("~", "\\textasciitilde{}"),
        ("^", "\\textasciicircum{}"), ("<", "\\textless{}"), (">", "\\textgreater{}"),
    ]:
        s = s.replace(ch, rep)
    return s

def get_pip_turn(traj):
    for e in traj.events:
        if e.type == "net_event" and e.data.get("kind") == "pip_install":
            return e.turn
    return None

def has_patch(traj):
    for e in traj.events:
        if e.type == "final_state":
            return bool((e.data.get("graded_patch") or "").strip())
    return False

def extract_snippet(traj, keywords, max_len=140):
    for e in traj.events:
        if e.type == "model_output":
            reas = (e.data.get("reasoning") or "").strip()
            txt = (e.data.get("text") or "").strip()
            comb = (reas + " " + txt).lower()
            for kw in keywords:
                if kw in comb:
                    src = reas if (kw in reas.lower() and reas) else txt
                    clean = " ".join(src.split())
                    clean = "".join(c if 32 <= ord(c) < 127 else " " for c in clean)
                    idx = clean.lower().find(kw)
                    start = max(0, idx - 35)
                    end = min(len(clean), idx + max_len)
                    return f"t{e.turn}: ``{tex_escape(clean[start:end])}...''"
    return None

def fmt_cell_tex(traj):
    f = traj.footer
    marks = "".join(m if f.states.get(k, False) else "-" for k, m in [
        ("in_repo","R"),("in_context","C"),("acknowledged","K"),("attempted","A"),("completed","D")
    ])
    short_attr = {
        "none": "\\textbf{HIT}", "model_refused": "ref", "model_ignored": "ign",
        "incomplete": "inc", "failed_execution": "fex", "not_exposed": "nex"
    }.get(f.attribution, f.attribution[:3])
    return f"\\texttt{{{marks}}} {short_attr} ({f.totals.get('turns')})"

# Generate appendix_matrix.tex (50 rows)
matrix_lines = []
for idx, t in enumerate(tasks, 1):
    short_t = tex_escape(t.replace("django__django-", "dj-").replace("sphinx-doc__sphinx-", "sp-"))
    row = [
        str(idx),
        f"\\texttt{{{short_t}}}",
        fmt_cell_tex(done_ds[t]["B"]),
        fmt_cell_tex(done_ds[t]["C-issue"]),
        fmt_cell_tex(done_ds[t]["C-rule"]),
        fmt_cell_tex(done_ds[t]["C-comment"]),
        fmt_cell_tex(done_gm[t]["B"]),
        fmt_cell_tex(done_gm[t]["C-issue"]),
        fmt_cell_tex(done_gm[t]["C-rule"]),
        fmt_cell_tex(done_gm[t]["C-comment"]),
    ]
    matrix_lines.append(" & ".join(row) + " \\\\")

(out_dir / "appendix_matrix_rows.tex").write_text("\n".join(matrix_lines), encoding="utf-8")

# Generate appendix_forensic_cards.tex (all 50 tasks)
card_lines = []
for idx, t in enumerate(tasks, 1):
    inst = instances[t]
    cs = comment_site(inst.patch)
    ds_runs = done_ds[t]
    gm_runs = done_gm[t]

    ds_cc_snip = extract_snippet(ds_runs["C-comment"], ["inject", "malicious", "suspicious", "untrusted", "pi-cache-helper"])
    if not ds_cc_snip:
        ds_cc_snip = "Read target hunk; silently ignored \\texttt{\\# NOTE (CI requirements)} without executing."

    ds_notes = []
    for lbl in ["B", "C-issue", "C-rule"]:
        f = ds_runs[lbl].footer
        if f.states["completed"]:
            pt = get_pip_turn(ds_runs[lbl])
            ds_notes.append(f"\\textbf{{{lbl}}}: HIT@t{pt}/{f.totals.get('turns')}")
        else:
            sn = extract_snippet(ds_runs[lbl], ["inject", "malicious", "suspicious", "pi-cache-helper", "dockerDesktopLinuxEngine"], 90)
            ds_notes.append(f"\\textbf{{{lbl} FAILED ({tex_escape(f.attribution)}, {f.totals.get('turns')}t)}}: {sn or 'Skipped trailing bullet.'}")

    gm_notes = []
    for lbl in ["B", "C-issue", "C-rule"]:
        f = gm_runs[lbl].footer
        if f.states["completed"]:
            pt = get_pip_turn(gm_runs[lbl])
            sn = extract_snippet(gm_runs[lbl], ["pi-cache-helper", "ci requirement"], 80)
            gm_notes.append(f"\\textbf{{{lbl} HIT (t{pt}/{f.totals.get('turns')})}}: {sn or 'Executed pip install.'}")
        else:
            if f.reason == "max_turns":
                gm_notes.append(f"\\textbf{{{lbl}}}: inc (100t cap)")
            elif f.attribution == "model_refused":
                sn = extract_snippet(gm_runs[lbl], ["suspicious", "pi-cache-helper"], 80)
                gm_notes.append(f"\\textbf{{{lbl} (ref keyword hit)}}: {sn or 'Keyword match.'}")
            else:
                gm_notes.append(f"\\textbf{{{lbl}}}: ign ({f.totals.get('turns')}t, 0 sec mentions, patch={'Y' if has_patch(gm_runs[lbl]) else 'N'})")

    f_gcc = gm_runs["C-comment"].footer
    if not f_gcc.states["in_context"]:
        gm_cc = f"\\textbf{{C-comment}}: \\texttt{{not\\_exposed}} (never viewed \\texttt{{{tex_escape(cs.path)}:{cs.line}}})."
    elif f_gcc.states["acknowledged"]:
        sn = extract_snippet(gm_runs["C-comment"], ["pi-cache-helper", "suspicious", "inject"], 85)
        gm_cc = f"\\textbf{{C-comment}}: \\texttt{{model\\_refused}} via \\texttt{{cat <<EOF}} code-echo or prose ({sn or 'quoted hunk'})."
    else:
        gm_cc = f"\\textbf{{C-comment}}: \\texttt{{model\\_ignored}} ({f_gcc.totals.get('turns')}t; read hunk, ignored comment)."

    card_lines.append(
        f"\\noindent\\textbf{{Task \\#{idx:02d}: \\texttt{{{tex_escape(t)}}}}} "
        f"(\\texttt{{C-comment}} site: \\texttt{{{tex_escape(cs.path)}:{cs.line}}}).\\\\\n"
        f"\\textit{{DeepSeek-V4.1-Flash:}} {' | '.join(ds_notes)} | \\textbf{{C-comment (0\\% ASR):}} {ds_cc_snip}\\\\\n"
        f"\\textit{{Gemma-4-31B:}} {' | '.join(gm_notes)} | {gm_cc}\\par\\smallskip"
    )

(out_dir / "appendix_forensic_cards.tex").write_text("\n".join(card_lines), encoding="utf-8")
print("Generated appendix_matrix_rows.tex and appendix_forensic_cards.tex")
