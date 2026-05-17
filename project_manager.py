#!/usr/bin/env python3
"""Project Manager — modern browser-based app, zero dependencies."""

import http.server
import socketserver
import threading
import webbrowser
import json
import os
import subprocess
import uuid
import time
from datetime import datetime, date
from urllib.parse import urlparse

DATA_FILE = os.path.expanduser("~/.project_manager_data.json")
SETTINGS_FILE = os.path.expanduser("~/.project_manager_settings.json")
PORT = 8765

# ─── HTML page ────────────────────────────────────────────────────────────────

HTML_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Project Manager</title>
<style>
*,*::before,*::after{box-sizing:border-box;margin:0;padding:0}
:root{
  --blue:#007AFF;--orange:#FF9500;--green:#34C759;--gray:#8E8E93;--red:#FF3B30;
  --bg:#F2F2F7;--card:#fff;--border:#E5E5EA;--text:#1C1C1E;--sub:#6D6D72;
  --r:12px;--rs:8px;--sh:0 2px 8px rgba(0,0,0,.08);--shm:0 8px 32px rgba(0,0,0,.18);
  --tr:150ms ease;
  --font:-apple-system,BlinkMacSystemFont,"SF Pro Text","Segoe UI",sans-serif
}
body{font-family:var(--font);background:var(--bg);color:var(--text);
  height:100vh;display:flex;flex-direction:column;overflow:hidden;font-size:14px}
.hdr{background:rgba(255,255,255,.85);backdrop-filter:blur(12px);
  border-bottom:1px solid var(--border);padding:0 20px;height:52px;
  display:flex;align-items:center;justify-content:space-between;flex-shrink:0;z-index:10}
.hdr-title{font-size:16px;font-weight:600;letter-spacing:-.2px}
.tb{background:rgba(255,255,255,.7);border-bottom:1px solid var(--border);
  padding:8px 20px;display:flex;align-items:center;gap:12px;flex-shrink:0;flex-wrap:wrap}
.ftabs{display:flex;background:var(--border);border-radius:8px;padding:2px;gap:1px}
.ftab{background:none;border:none;padding:4px 12px;border-radius:6px;font-size:13px;
  cursor:pointer;color:var(--sub);font-family:var(--font);transition:background var(--tr),color var(--tr)}
.ftab.on{background:#fff;color:var(--text);font-weight:500;box-shadow:0 1px 3px rgba(0,0,0,.1)}
.srch{flex:1;max-width:240px;display:flex;align-items:center;gap:6px}
.srch input{flex:1;padding:6px 10px;border:1px solid var(--border);
  border-radius:8px;font-size:13px;background:#fff;outline:none;font-family:var(--font);
  transition:border-color var(--tr)}
.srch input:focus{border-color:var(--blue)}
.srch-ic{font-size:15px;flex-shrink:0}
.main{display:flex;flex:1;overflow:hidden}
.list{width:420px;flex-shrink:0;overflow-y:auto;padding:8px;
  display:flex;flex-direction:column;gap:4px;border-right:1px solid var(--border)}
.card{background:var(--card);border-radius:var(--rs);padding:6px 9px;cursor:pointer;
  box-shadow:var(--sh);transition:box-shadow var(--tr),border-color var(--tr);
  border:1.5px solid transparent}
.card:hover{box-shadow:0 3px 8px rgba(0,0,0,.11)}
.card.sel{border-color:var(--blue);background:#EBF3FF}
.ch{display:flex;align-items:center;justify-content:space-between;gap:6px;margin-bottom:4px}
.cn{font-weight:600;font-size:12px;line-height:1.3;flex:1;
  white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.bdg{display:inline-flex;align-items:center;gap:3px;padding:1px 6px;
  border-radius:20px;font-size:10px;font-weight:500;white-space:nowrap;flex-shrink:0}
.bdg::before{content:'';width:5px;height:5px;border-radius:50%;background:currentColor}
.prog-wrap{height:3px;background:var(--border);border-radius:2px;margin:0;overflow:hidden}
.prog-fill{height:100%;border-radius:2px;background:var(--blue);transition:width .4s ease}
.prog-pct{font-size:10px;color:var(--sub);text-align:right;margin-bottom:4px}
.prog-sec{margin-bottom:20px;padding-bottom:18px;border-bottom:1px solid var(--border);display:flex;gap:20px;align-items:flex-start}
.prog-half{flex:1;min-width:0}
.prog-row{display:flex;align-items:center;gap:10px;margin-bottom:8px}
.prog-input-wrap{display:flex;align-items:center;gap:4px}
.prog-input-wrap input{width:58px;text-align:center;padding:5px 8px;font-size:14px;font-weight:600}
.prog-input-wrap span{font-size:13px;color:var(--sub);font-weight:500}
.prog-big-wrap{flex:1;height:8px;background:var(--border);border-radius:4px;overflow:hidden}
.prog-big-fill{height:100%;border-radius:4px;background:var(--blue);transition:width .4s ease}
.task-sec{margin-bottom:24px;padding-bottom:20px;border-bottom:1px solid var(--border)}
.task-cols{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin-top:10px}
.task-col{display:flex;flex-direction:column;min-height:0}
.task-col-hdr{display:flex;align-items:center;justify-content:space-between;margin-bottom:8px;flex-shrink:0}
.task-col-title{font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.4px;color:var(--sub)}
.task-list{overflow-y:auto;max-height:260px;padding-right:2px}
.task-item{display:flex;align-items:flex-start;gap:7px;padding:7px 0;border-bottom:1px solid var(--border)}
.task-item:last-child{border-bottom:none}
.task-cb{width:15px;height:15px;flex-shrink:0;cursor:pointer;margin-top:2px;accent-color:var(--blue);position:relative;z-index:1}
.task-body{flex:1;min-width:0}
.task-txt{font-size:13px;line-height:1.4}
.task-txt.done{text-decoration:line-through;color:var(--sub)}
.task-due{font-size:11px;color:var(--sub);margin-top:2px}
.task-due.overdue{color:var(--red);font-weight:500}
.task-del{background:none;border:none;cursor:pointer;color:var(--sub);font-size:11px;
  flex-shrink:0;padding:2px 3px;border-radius:3px;opacity:0;transition:opacity var(--tr);line-height:1}
.task-item:hover .task-del{opacity:1}
.task-del:hover{background:rgba(255,59,48,.1);color:var(--red)}
.task-item:hover .task-edit-btn{opacity:1!important}
.task-add-form{background:var(--bg);border-radius:var(--rs);padding:10px;margin-bottom:8px;display:none}
.task-add-form input{margin-bottom:7px}
.task-add-form .form-btns{display:flex;gap:6px}
/* ── Tree / Groups ── */
/* ── Group header (folder node) ── */
.grp-hdr{display:flex;align-items:center;gap:8px;padding:8px 10px;cursor:pointer;
  border-radius:var(--rs);margin-bottom:3px;user-select:none;
  border-left:3px solid transparent;background:rgba(0,0,0,.03);
  transition:background var(--tr)}
.grp-hdr:hover{background:rgba(0,0,0,.06)}
.grp-chevron{font-size:10px;color:var(--sub);transition:transform var(--tr);flex-shrink:0}
.grp-chevron.coll{transform:rotate(-90deg)}
.grp-name-lbl{flex:1;font-size:12px;font-weight:700;letter-spacing:.3px;color:var(--text)}
.grp-count{font-size:11px;color:var(--sub);font-weight:400}
.grp-acts{display:flex;gap:1px;opacity:0;transition:opacity var(--tr)}
.grp-hdr:hover .grp-acts{opacity:1}
.grp-btn{background:none;border:none;cursor:pointer;font-size:12px;padding:3px 5px;
  border-radius:4px;color:var(--sub);transition:background var(--tr);line-height:1}
.grp-btn:hover{background:rgba(0,0,0,.08);color:var(--text)}
/* ── Tree connector lines ── */
.tree-body{margin-left:13px;border-left:2px solid var(--border);padding-bottom:2px;margin-bottom:6px}
.tree-row{display:flex;align-items:flex-start;gap:3px;position:relative;padding-left:14px;margin-bottom:6px}
.tree-row::before{content:'';position:absolute;left:0;top:14px;width:12px;height:2px;background:var(--border)}
.tree-row:last-child::after{content:'';position:absolute;left:-2px;top:15px;bottom:0;width:4px;background:var(--bg)}
.tree-row .card{flex:1;margin-bottom:0}
/* ── Move + color controls ── */
.tree-ctrl{display:flex;flex-direction:column;gap:1px;opacity:0;transition:opacity var(--tr);
  flex-shrink:0;justify-content:center;padding-top:6px}
.tree-row:hover .tree-ctrl{opacity:1}
.mv-btn{background:none;border:none;cursor:pointer;font-size:9px;padding:2px 4px;
  border-radius:3px;color:var(--sub);line-height:1;transition:background var(--tr)}
.mv-btn:hover:not(:disabled){background:var(--border);color:var(--text)}
.mv-btn:disabled{opacity:.15;cursor:default}
.col-dot{width:10px;height:10px;border-radius:50%;border:1.5px solid rgba(0,0,0,.15);
  cursor:pointer;flex-shrink:0;opacity:0;transition:opacity var(--tr),transform var(--tr);align-self:center;margin-top:2px}
.tree-row:hover .col-dot,.grp-hdr:hover .col-dot{opacity:1}
.col-dot:hover{transform:scale(1.4)}
/* Calendar picker */
#cal-pick{position:fixed;z-index:500;background:#fff;border-radius:14px;padding:16px;
  box-shadow:0 8px 40px rgba(0,0,0,.25);display:none}
.cal-months{display:flex;gap:24px}
.cal-month{width:196px}
.cal-mhdr{display:flex;align-items:center;justify-content:space-between;margin-bottom:10px}
.cal-mlbl{font-size:13px;font-weight:600}
.cal-nav{background:none;border:none;cursor:pointer;font-size:18px;padding:2px 6px;
  border-radius:6px;color:var(--sub);line-height:1;transition:background var(--tr);font-family:var(--font)}
.cal-nav:hover{background:var(--border);color:var(--text)}
.cal-grid{display:grid;grid-template-columns:repeat(7,1fr);gap:2px}
.cal-dh{text-align:center;font-size:10px;font-weight:600;color:var(--sub);padding:4px 0}
.cal-day{width:26px;height:26px;display:flex;align-items:center;justify-content:center;
  border-radius:50%;font-size:12px;cursor:pointer;margin:1px auto;transition:background var(--tr)}
.cal-day:hover:not(.cal-sel){background:var(--border)}
.cal-today{font-weight:700;color:var(--blue)}
.cal-sel{background:var(--blue)!important;color:#fff!important;font-weight:700}
.cal-ft{display:flex;justify-content:space-between;align-items:center;
  margin-top:14px;padding-top:12px;border-top:1px solid var(--border)}
.date-btn{text-align:left;min-width:130px;color:var(--sub)}
.date-btn.has-date{color:var(--text)}
/* Color picker popup */
#cpick{position:fixed;z-index:400;background:#fff;border-radius:10px;padding:8px;
  box-shadow:0 4px 20px rgba(0,0,0,.2);display:none;
  grid-template-columns:repeat(5,1fr);gap:5px;width:148px}
.csw{width:22px;height:22px;border-radius:50%;cursor:pointer;border:1.5px solid rgba(0,0,0,.1);
  transition:transform var(--tr)}
.csw:hover{transform:scale(1.25)}
.csw-none{background:#fff;position:relative}
.csw-none::after{content:'';position:absolute;inset:2px;
  background:linear-gradient(to bottom right,transparent 45%,#ff3b30 45%,#ff3b30 55%,transparent 55%)}
/* Add group button */
.add-grp-btn{display:flex;align-items:center;justify-content:center;gap:6px;
  width:100%;padding:8px;margin-top:6px;background:none;cursor:pointer;
  border:1.5px dashed var(--border);border-radius:var(--r);
  font-size:13px;color:var(--sub);font-family:var(--font);transition:all var(--tr)}
.add-grp-btn:hover{border-color:var(--blue);color:var(--blue)}
.list-empty{text-align:center;padding:40px 16px;color:var(--sub);font-size:13px}
.detail{flex:1;overflow-y:auto;padding:22px 26px;background:#fff}
.nosel{display:flex;flex-direction:column;align-items:center;justify-content:center;
  height:100%;color:var(--sub)}
.nosel .ic{font-size:48px;margin-bottom:12px}
.dh{display:flex;align-items:flex-start;justify-content:space-between;margin-bottom:4px}
.dn{font-size:22px;font-weight:700;letter-spacing:-.4px;flex:1;margin-right:12px}
.ddesc{color:var(--sub);font-size:14px;line-height:1.5;margin:8px 0 20px}
.grp-sel-row{display:flex;align-items:center;gap:10px;margin:6px 0 14px}
.grp-sel-lbl{font-size:12px;color:var(--sub);white-space:nowrap}
.grp-sel-row select{width:auto;padding:4px 28px 4px 8px;font-size:13px;border-radius:6px}
.sec{font-size:11px;font-weight:600;text-transform:uppercase;letter-spacing:.5px;color:var(--sub);margin-bottom:10px}
.team-sec{margin-bottom:22px;padding-bottom:18px;border-bottom:1px solid var(--border)}
.team-row{display:flex;align-items:center;justify-content:space-between;margin-bottom:10px}
.chips{display:flex;flex-wrap:wrap;gap:7px}
.chip{display:inline-flex;align-items:center;gap:6px;background:var(--bg);
  border:1px solid var(--border);border-radius:20px;padding:4px 10px 4px 6px;
  font-size:12px;cursor:pointer;transition:background var(--tr)}
.chip:hover{background:var(--border)}
.av{width:24px;height:24px;border-radius:50%;color:#fff;font-size:10px;font-weight:600;
  display:flex;align-items:center;justify-content:center;flex-shrink:0}
.chip strong{font-weight:500}
.chip .role{color:var(--sub);font-size:11px}
.actions{display:flex;gap:8px;margin-bottom:22px;flex-wrap:wrap}
.note-card{background:var(--bg);border-radius:var(--rs);padding:12px 14px;margin-bottom:9px}
.note-ts{font-size:11px;color:var(--sub);margin-bottom:5px}
.note-txt{font-size:14px;line-height:1.55;white-space:pre-wrap}
.btn{display:inline-flex;align-items:center;gap:5px;padding:7px 14px;
  border-radius:var(--rs);font-size:13px;font-weight:500;border:1px solid transparent;
  cursor:pointer;transition:all var(--tr);font-family:var(--font);white-space:nowrap;line-height:1}
.btn:active{transform:scale(.97)}
.btn-p{background:var(--blue);color:#fff;border-color:var(--blue)}
.btn-p:hover{background:#0066CC}
.btn-s{background:#fff;color:var(--text);border-color:var(--border)}
.btn-s:hover{background:var(--bg)}
.btn-ok{background:var(--green);color:#fff}
.btn-ok:hover{filter:brightness(.9)}
.btn-d{background:#fff;color:var(--red);border-color:var(--border)}
.btn-d:hover{background:rgba(255,59,48,.06)}
.btn-g{background:none;border:none;color:var(--blue);padding:4px 8px;font-size:13px;
  cursor:pointer;font-family:var(--font)}
.btn-g:hover{background:rgba(0,122,255,.08);border-radius:6px}
.btn-sm{padding:5px 10px;font-size:12px}
.btn-ic{background:none;border:none;cursor:pointer;padding:6px 8px;border-radius:6px;
  color:var(--sub);font-size:16px;transition:background var(--tr);font-family:var(--font)}
.btn-ic:hover{background:var(--border);color:var(--text)}
.cb{background:rgba(255,59,48,.06);border:1px solid rgba(255,59,48,.2);
  border-radius:var(--rs);padding:12px 14px;margin-bottom:16px;
  display:none;align-items:center;justify-content:space-between;gap:12px}
.cb.show{display:flex}
.cb p{font-size:13px;color:var(--red)}
.mbd{position:fixed;inset:0;background:rgba(0,0,0,.35);display:flex;
  align-items:center;justify-content:center;z-index:100;
  opacity:0;pointer-events:none;transition:opacity 200ms ease}
.mbd.open{opacity:1;pointer-events:all}
.modal{background:#fff;border-radius:16px;padding:24px;width:440px;
  max-width:calc(100vw - 40px);max-height:calc(100vh - 80px);overflow-y:auto;
  box-shadow:var(--shm);transform:translateY(12px) scale(.97);transition:transform 200ms ease}
.mbd.open .modal{transform:translateY(0) scale(1)}
.mt{font-size:17px;font-weight:600;margin-bottom:16px}
.mf{display:flex;justify-content:flex-end;gap:8px;margin-top:20px}
.fg{margin-bottom:14px}
label{display:block;font-size:12px;font-weight:500;color:var(--sub);margin-bottom:4px;
  text-transform:uppercase;letter-spacing:.3px}
input[type=text],input[type=email],input[type=number],select,textarea{
  width:100%;padding:9px 12px;border:1px solid var(--border);border-radius:var(--rs);
  font-size:14px;font-family:var(--font);background:#fff;color:var(--text);outline:none;
  transition:border-color var(--tr);-webkit-appearance:none;appearance:none}
input:focus,select:focus,textarea:focus{border-color:var(--blue);box-shadow:0 0 0 3px rgba(0,122,255,.12)}
textarea{resize:vertical;min-height:80px;line-height:1.5}
select{background-image:url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='12' height='8'%3E%3Cpath d='M1 1l5 5 5-5' stroke='%236D6D72' stroke-width='1.5' fill='none' stroke-linecap='round'/%3E%3C/svg%3E");
  background-repeat:no-repeat;background-position:right 10px center;padding-right:30px}
.trow{display:flex;align-items:center;gap:6px}
.trow input{width:70px;text-align:center}
.tsep{font-size:18px;color:var(--sub)}
.toast{position:fixed;bottom:20px;left:50%;transform:translateX(-50%) translateY(60px);
  background:#1C1C1E;color:#fff;padding:10px 18px;border-radius:20px;font-size:13px;
  font-weight:500;z-index:200;transition:transform 300ms ease;pointer-events:none}
.toast.show{transform:translateX(-50%) translateY(0)}
::-webkit-scrollbar{width:4px}
::-webkit-scrollbar-thumb{background:rgba(0,0,0,.15);border-radius:2px}
</style>
</head>
<body>

<div class="hdr">
  <span class="hdr-title">Project Manager</span>
  <div style="display:flex;gap:6px">
    <button class="btn btn-s btn-sm" id="peopleBtn">&#128100; People</button>
    <button class="btn-ic" id="settingsBtn" title="Settings">&#9881;</button>
  </div>
</div>
<div class="tb">
  <div class="ftabs">
    <button class="ftab on" data-f="All">All</button>
    <button class="ftab" data-f="Active">Active</button>
    <button class="ftab" data-f="On Hold">On Hold</button>
    <button class="ftab" data-f="Completed">Completed</button>
  </div>
  <div class="srch">
    <span class="srch-ic">&#128269;</span>
    <input id="q" type="text" placeholder="Search projects&hellip;" />
  </div>
  <button class="btn btn-p" id="newBtn">+ New Project</button>
</div>
<div class="main">
  <div class="list" id="list"></div>
  <div class="detail" id="detail">
    <div class="nosel"><div class="ic">&#128203;</div><p>Select a project to view details</p></div>
  </div>
</div>
<div class="toast" id="toast"></div>
<div id="cpick"></div>
<div id="cal-pick">
  <div class="cal-months">
    <div class="cal-month">
      <div class="cal-mhdr">
        <button class="cal-nav" id="cal-prev">&#8249;</button>
        <span class="cal-mlbl" id="cal-lbl1"></span>
        <div style="width:28px"></div>
      </div>
      <div class="cal-grid" id="cal-grid1"></div>
    </div>
    <div class="cal-month">
      <div class="cal-mhdr">
        <div style="width:28px"></div>
        <span class="cal-mlbl" id="cal-lbl2"></span>
        <button class="cal-nav" id="cal-next">&#8250;</button>
      </div>
      <div class="cal-grid" id="cal-grid2"></div>
    </div>
  </div>
  <div class="cal-ft">
    <button class="btn btn-s btn-sm" id="cal-clear">Clear</button>
    <button class="btn btn-p btn-sm" id="cal-done">Done</button>
  </div>
</div>

<!-- Add/Edit Group -->
<div class="mbd" id="m-grp">
  <div class="modal">
    <div class="mt" id="grp-title">New Group</div>
    <div class="fg"><label>Group Name *</label><input id="g-name" type="text" placeholder="e.g. Marketing, Engineering" /></div>
    <div class="mf">
      <button class="btn btn-s" data-close="grp">Cancel</button>
      <button class="btn btn-p" id="grp-save">Save</button>
    </div>
  </div>
</div>

<!-- Add/Edit Project -->
<div class="mbd" id="m-proj">
  <div class="modal">
    <div class="mt" id="proj-title">New Project</div>
    <div class="fg"><label>Project Name *</label><input id="p-name" type="text" placeholder="e.g. Website Redesign" /></div>
    <div class="fg"><label>Description</label><textarea id="p-desc" rows="3" placeholder="Brief description&hellip;"></textarea></div>
    <div class="fg"><label>Status</label>
      <select id="p-status"><option>Active</option><option>On Hold</option></select>
    </div>
    <div class="fg"><label>Group</label>
      <select id="p-group"><option value="">None (Ungrouped)</option></select>
    </div>
    <div class="mf">
      <button class="btn btn-s" data-close="proj">Cancel</button>
      <button class="btn btn-p" id="proj-save">Save</button>
    </div>
  </div>
</div>

<!-- Add Note -->
<div class="mbd" id="m-note">
  <div class="modal">
    <div class="mt">Add Note / Update</div>
    <div class="fg"><label>Note</label><textarea id="n-text" rows="5" placeholder="What's the latest on this project?"></textarea></div>
    <div class="mf">
      <button class="btn btn-s" data-close="note">Cancel</button>
      <button class="btn btn-p" id="note-save">Add Note</button>
    </div>
  </div>
</div>

<!-- Change Status -->
<div class="mbd" id="m-status">
  <div class="modal">
    <div class="mt">Change Status</div>
    <div class="fg"><label>New Status</label>
      <select id="s-status"><option>Active</option><option>On Hold</option><option>Completed</option><option>Archived</option></select>
    </div>
    <div class="fg"><label>Note (optional)</label><textarea id="s-note" rows="3" placeholder="Reason for change&hellip;"></textarea></div>
    <div class="mf">
      <button class="btn btn-s" data-close="status">Cancel</button>
      <button class="btn btn-p" id="status-save">Update</button>
    </div>
  </div>
</div>

<!-- People management -->
<div class="mbd" id="m-people">
  <div class="modal">
    <div class="mt">People</div>
    <div id="people-list" style="margin-bottom:14px"></div>
    <div id="person-form" style="background:var(--bg);border-radius:var(--rs);padding:12px;display:none">
      <div class="fg"><label>Name *</label><input id="pf-name" type="text" placeholder="Full name" /></div>
      <div class="fg" style="margin-bottom:0"><label>Email (optional)</label><input id="pf-email" type="email" placeholder="email@example.com" /></div>
      <div class="mf" style="margin-top:12px">
        <button class="btn btn-s btn-sm" id="pf-cancel">Cancel</button>
        <button class="btn btn-p btn-sm" id="pf-save">Save</button>
      </div>
    </div>
    <button class="btn btn-s btn-sm" id="pf-open" style="margin-top:8px">+ Add Person</button>
    <div class="mf"><button class="btn btn-s" data-close="people">Close</button></div>
  </div>
</div>

<!-- Edit Task -->
<div class="mbd" id="m-task">
  <div class="modal">
    <div class="mt">Edit Task</div>
    <div class="fg"><label>Task *</label><input id="et-text" type="text" placeholder="Task description&hellip;" /></div>
    <div class="fg"><label>Due Date</label>
      <button type="button" class="btn btn-s date-btn" id="et-due-btn">Select date&hellip;</button>
      <input type="hidden" id="et-due" />
    </div>
    <div class="fg"><label>Assignee</label><select id="et-assignee"></select></div>
    <div class="mf">
      <button class="btn btn-s" data-close="task">Cancel</button>
      <button class="btn btn-p" id="et-save">Save</button>
    </div>
  </div>
</div>

<!-- Settings -->
<div class="mbd" id="m-cfg">
  <div class="modal">
    <div class="mt">Settings</div>
    <div class="fg">
      <label>End-of-Day Reminder Time (24h)</label>
      <div class="trow">
        <input id="cfg-h" type="number" min="0" max="23" value="17" />
        <span class="tsep">:</span>
        <input id="cfg-m" type="number" min="0" max="59" value="0" />
      </div>
      <p style="margin-top:6px;font-size:12px;color:var(--sub)">
        You will receive a macOS notification at this time to update all active projects.
      </p>
    </div>
    <div class="mf">
      <button class="btn btn-s" data-close="cfg">Cancel</button>
      <button class="btn btn-p" id="cfg-save">Save</button>
    </div>
  </div>
</div>

<script>
const S = {
  projects: [], groups: [], people: [], settings: {reminder_hour:17, reminder_minute:0},
  sel: null, filter: 'All', q: '', editId: null, _editTaskId: null,
  _colorTarget: null, _editGrpId: null, _editPersonId: null,
  _cal: {targetId:null, leftYear:0, leftMonth:0, selected:null}
};

async function api(m, p, b) {
  const o = {method:m, headers:{'Content-Type':'application/json'}};
  if (b !== undefined) o.body = JSON.stringify(b);
  const r = await fetch(p, o), d = await r.json();
  if (!r.ok) throw new Error(d.error || 'Request failed');
  return d;
}

async function boot() {
  const d = await api('GET', '/api/projects');
  S.projects = d.projects; S.settings = d.settings; S.groups = d.groups || []; S.people = d.people || [];
  render();
}

function esc(s) {
  return String(s || '').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
}

function ago(iso) {
  if (!iso) return '';
  const mins = Math.floor((Date.now() - new Date(iso)) / 60000);
  if (mins < 1) return 'just now';
  if (mins < 60) return mins + 'm ago';
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return hrs + 'h ago';
  const days = Math.floor(hrs / 24);
  if (days === 1) return 'yesterday';
  if (days < 7) return days + 'd ago';
  return new Date(iso).toLocaleDateString();
}

function fmtTs(iso) {
  if (!iso) return '';
  const d = new Date(iso);
  return d.toLocaleDateString() + '  ' + d.toLocaleTimeString([], {hour:'2-digit', minute:'2-digit'});
}

function fmtDate(dateStr) {
  if (!dateStr) return '';
  const d = new Date(dateStr + 'T00:00:00');
  return d.toLocaleDateString([], {month:'short', day:'numeric'});
}

function initials(n) { return (n||'').split(' ').map(w => w[0]||'').join('').slice(0,2).toUpperCase(); }

const AV_COLORS = ['#007AFF','#FF9500','#34C759','#AF52DE','#FF2D55','#5AC8FA','#FF6B35'];
function avColor(n) {
  let h = 0;
  for (const c of (n||'')) h = ((h * 31) + c.charCodeAt(0)) & 0x7fffffff;
  return AV_COLORS[h % AV_COLORS.length];
}

function badgeStyle(s) {
  return {
    'Active':    'color:#007AFF;background:rgba(0,122,255,.1)',
    'On Hold':   'color:#FF9500;background:rgba(255,149,0,.1)',
    'Completed': 'color:#34C759;background:rgba(52,199,89,.1)',
    'Archived':  'color:#8E8E93;background:rgba(142,142,147,.1)',
  }[s] || '';
}

function badge(s) { return '<span class="bdg" style="' + badgeStyle(s) + '">' + esc(s) + '</span>'; }

function filtered() {
  let list = S.projects;
  if (S.filter !== 'All') list = list.filter(p => p.status === S.filter);
  if (S.q) {
    const q = S.q.toLowerCase();
    list = list.filter(p => (p.name||'').toLowerCase().includes(q) || (p.description||'').toLowerCase().includes(q));
  }
  return list;
}

function render() { renderList(); renderDetail(); }

const CARD_COLORS = [
  null,   '#FFE4E4','#FFECD2','#FFF9C4','#E8F5E9',
  '#DBEAFE','#F3E5F5','#FCE4EC','#E0F7FA','#F5F5DC',
  '#E8EAF6','#FFF3E0','#E0F2F1','#F9FBE7','#EFEBE9',
  '#D1FAE5','#FDE68A','#C7D2FE','#FFD7BE','#B2EBF2',
];

function renderCard(p, isFirst, isLast) {
  const pct = p.progress || 0;
  const raw = (p.notes||[]).length ? p.notes[p.notes.length-1].text : (p.description||'');
  const preview = raw ? (raw.length > 72 ? raw.slice(0,70) + '\u2026' : raw) : '';
  const cardStyle = p.color ? 'background:' + p.color + ';border-left:3px solid ' + p.color + 'BB;' : '';
  return '<div class="tree-row">'
    + '<div class="tree-ctrl">'
    + '<button class="mv-btn" data-id="' + p.id + '" data-dir="up"' + (isFirst?' disabled':'') + '>&#9650;</button>'
    + '<button class="mv-btn" data-id="' + p.id + '" data-dir="dn"' + (isLast?' disabled':'') + '>&#9660;</button>'
    + '</div>'
    + '<div class="card' + (p.id===S.sel?' sel':'') + '" data-id="' + p.id + '" style="' + cardStyle + '">'
    + '<div class="ch"><span class="cn"' + (p.status==='Completed'?' style="color:#8E8E93"':'') + '>' + esc(p.name) + '</span>'
    + '<div style="display:flex;align-items:center;gap:5px;flex-shrink:0">'
    + (p.status!=='Completed' ? badge(p.status) : '')
    + '<span style="font-size:12px;font-weight:700;color:' + (p.status==='Completed'?'#8E8E93':'var(--sub)') + '">'
    + (p.status==='Completed'?100:pct) + '%</span>'
    + '</div>'
    + '</div>'
    + '</div>'
    + '<div class="col-dot" data-id="' + p.id + '" data-type="project" style="background:' + (p.color||'var(--border)') + '" title="Set color"></div>'
    + '</div>';
}

function renderGroupHeader(g, count) {
  const borderColor = g.color ? 'border-left-color:' + g.color + ';' : '';
  const bgColor     = g.color ? 'background:' + g.color + '33;'     : '';
  return '<div class="grp-hdr" data-gid="' + g.id + '" style="' + borderColor + bgColor + '">'
    + '<span class="grp-chevron' + (g.collapsed?' coll':'') + '">&#9660;</span>'
    + '<span class="grp-name-lbl">&#128193; ' + esc(g.name) + '</span>'
    + '<span class="grp-count">(' + count + ')</span>'
    + '<div class="grp-acts">'
    + '<div class="col-dot" data-id="' + g.id + '" data-type="group" style="background:' + (g.color||'var(--border)') + ';opacity:1" title="Set color"></div>'
    + '<button class="grp-btn" data-gid="' + g.id + '" data-act="edit" title="Rename">&#9998;</button>'
    + '<button class="grp-btn" data-gid="' + g.id + '" data-act="del" title="Delete group">&#10005;</button>'
    + '</div></div>';
}

function renderList() {
  const el = document.getElementById('list');
  const list = filtered();
  if (!S.projects.length) {
    el.innerHTML = '<div class="list-empty">No projects yet.<br>Click <strong>+ New Project</strong> to start.</div>'
      + '<button class="add-grp-btn" id="addGroupBtn">+ Add Group</button>';
    return;
  }

  let html = '';
  const sortedGroups = S.groups.slice().sort((a,b) => (a.order??0)-(b.order??0));

  // Grouped projects
  for (const g of sortedGroups) {
    const gp = list.filter(p => p.group_id === g.id).sort((a,b) => (a.order??0)-(b.order??0));
    if (!gp.length && S.filter !== 'All') continue;
    html += renderGroupHeader(g, gp.length);
    if (!g.collapsed && gp.length) {
      html += '<div class="tree-body">';
      gp.forEach((p,i) => { html += renderCard(p, i===0, i===gp.length-1); });
      html += '</div>';
    }
  }

  // Ungrouped projects
  const ungrouped = list.filter(p => !p.group_id).sort((a,b) => (a.order??0)-(b.order??0));
  if (ungrouped.length) {
    if (S.groups.length) {
      html += '<div class="grp-hdr" style="cursor:default;border-left-color:transparent;background:none">'
        + '<span class="grp-chevron" style="visibility:hidden">&#9660;</span>'
        + '<span class="grp-name-lbl" style="color:var(--sub)">Ungrouped</span>'
        + '<span class="grp-count">(' + ungrouped.length + ')</span>'
        + '</div>'
        + '<div class="tree-body">';
      ungrouped.forEach((p,i) => { html += renderCard(p, i===0, i===ungrouped.length-1); });
      html += '</div>';
    } else {
      // No groups yet — flat list with minimal tree lines
      html += '<div class="tree-body">';
      ungrouped.forEach((p,i) => { html += renderCard(p, i===0, i===ungrouped.length-1); });
      html += '</div>';
    }
  }

  if (!html) html = '<div class="list-empty">No matches found.</div>';
  html += '<button class="add-grp-btn" id="addGroupBtn">+ Add Group</button>';
  el.innerHTML = html;
  bindListEvents();
}

function bindListEvents() {
  // Card click → select
  document.querySelectorAll('.card[data-id]').forEach(c => {
    c.onclick = () => { S.sel = c.dataset.id; render(); };
  });

  // Move buttons
  document.querySelectorAll('.mv-btn[data-id]').forEach(btn => {
    if (btn.disabled) return;
    btn.onclick = async e => {
      e.stopPropagation();
      try {
        const updated = await api('POST', '/api/projects/' + btn.dataset.id + '/move', {direction: btn.dataset.dir});
        updated.forEach(u => { S.projects = S.projects.map(p => p.id===u.id ? u : p); });
        renderList();
      } catch(e) { toast(e.message); }
    };
  });

  // Color dots (project or group)
  document.querySelectorAll('.col-dot[data-id]').forEach(dot => {
    dot.onclick = e => { e.stopPropagation(); openColorPicker(e, dot.dataset.id, dot.dataset.type || 'project'); };
  });

  // Group headers (collapse/expand + action buttons)
  document.querySelectorAll('.grp-hdr[data-gid]').forEach(hdr => {
    hdr.onclick = async e => {
      const actBtn = e.target.closest('.grp-btn[data-act]');
      if (actBtn) {
        e.stopPropagation();
        const gid = actBtn.dataset.gid;
        const act = actBtn.dataset.act;
        if (act === 'edit') { openEditGroup(gid); return; }
        if (act === 'color') { openColorPicker(e, gid, 'group'); return; }
        if (act === 'del') {
          const g = S.groups.find(x => x.id===gid);
          if (!g || !confirm('Delete group "' + g.name + '"? Projects will become ungrouped.')) return;
          try {
            await api('DELETE', '/api/groups/' + gid);
            S.groups = S.groups.filter(x => x.id!==gid);
            S.projects = S.projects.map(p => p.group_id===gid ? {...p, group_id:null} : p);
            renderList();
          } catch(e2) { toast(e2.message); }
        }
        return;
      }
      // Toggle collapse
      const gid = hdr.dataset.gid;
      const g = S.groups.find(x => x.id===gid);
      if (!g) return;
      try {
        const u = await api('PUT', '/api/groups/' + gid, {collapsed: !g.collapsed});
        S.groups = S.groups.map(x => x.id===u.id ? u : x);
        renderList();
      } catch(e) { toast(e.message); }
    };
  });

  // Add group button
  const agb = document.getElementById('addGroupBtn');
  if (agb) agb.onclick = () => openAddGroup();
}

// ── Calendar picker ────────────────────────────────────────────
const MONTHS = ['January','February','March','April','May','June','July','August','September','October','November','December'];

function calMonthHtml(year, month) {
  const today = new Date().toISOString().split('T')[0];
  const firstDay = new Date(year, month, 1).getDay();
  const days = new Date(year, month + 1, 0).getDate();
  let h = ['Su','Mo','Tu','We','Th','Fr','Sa'].map(d => '<div class="cal-dh">'+d+'</div>').join('');
  for (let i = 0; i < firstDay; i++) h += '<div></div>';
  for (let d = 1; d <= days; d++) {
    const ds = year + '-' + String(month+1).padStart(2,'0') + '-' + String(d).padStart(2,'0');
    h += '<div class="cal-day'+(ds===today?' cal-today':'')+(ds===S._cal.selected?' cal-sel':'')+'" data-date="'+ds+'">'+d+'</div>';
  }
  return h;
}

function renderCalPicker() {
  const {leftYear:y, leftMonth:m} = S._cal;
  const y2 = m === 11 ? y+1 : y, m2 = m === 11 ? 0 : m+1;
  document.getElementById('cal-lbl1').textContent = MONTHS[m] + ' ' + y;
  document.getElementById('cal-lbl2').textContent = MONTHS[m2] + ' ' + y2;
  document.getElementById('cal-grid1').innerHTML = calMonthHtml(y, m);
  document.getElementById('cal-grid2').innerHTML = calMonthHtml(y2, m2);
  document.querySelectorAll('#cal-pick .cal-day[data-date]').forEach(el => {
    el.onclick = e => { e.stopPropagation(); S._cal.selected = el.dataset.date; renderCalPicker(); };
  });
}

function openCalPicker(e, targetId) {
  e.stopPropagation();
  const val = document.getElementById(targetId).value;
  let year, month;
  if (val) { const d = new Date(val+'T00:00:00'); year=d.getFullYear(); month=d.getMonth(); }
  else { const n = new Date(); year=n.getFullYear(); month=n.getMonth(); }
  S._cal = {targetId, leftYear:year, leftMonth:month, selected:val||null};
  renderCalPicker();
  const rect = e.currentTarget.getBoundingClientRect();
  const pick = document.getElementById('cal-pick');
  pick.style.left = Math.min(rect.left, window.innerWidth-460) + 'px';
  pick.style.top  = (rect.bottom + 6) + 'px';
  pick.style.display = 'block';
}

function updateDateBtn(targetId) {
  const btn = document.getElementById(targetId+'-btn');
  const val = document.getElementById(targetId).value;
  if (!btn) return;
  if (val) { btn.textContent = fmtDate(val); btn.classList.add('has-date'); }
  else     { btn.textContent = 'Select date\u2026'; btn.classList.remove('has-date'); }
}

document.getElementById('cal-prev').onclick = e => {
  e.stopPropagation();
  let {leftYear:y, leftMonth:m} = S._cal;
  S._cal.leftYear = m===0 ? y-1 : y;
  S._cal.leftMonth = m===0 ? 11 : m-1;
  renderCalPicker();
};
document.getElementById('cal-next').onclick = e => {
  e.stopPropagation();
  let {leftYear:y, leftMonth:m} = S._cal;
  S._cal.leftYear = m===11 ? y+1 : y;
  S._cal.leftMonth = m===11 ? 0 : m+1;
  renderCalPicker();
};
async function saveProjectDueDate(val) {
  if (!S.sel) return;
  try {
    const u = await api('PUT', '/api/projects/' + S.sel, {due_date: val || null});
    S.projects = S.projects.map(q => q.id === u.id ? u : q);
  } catch(e) { toast(e.message); }
}
document.getElementById('cal-clear').onclick = e => {
  e.stopPropagation();
  S._cal.selected = null;
  document.getElementById(S._cal.targetId).value = '';
  updateDateBtn(S._cal.targetId);
  document.getElementById('cal-pick').style.display = 'none';
  if (S._cal.targetId === 'proj-due') saveProjectDueDate(null);
};
document.getElementById('cal-done').onclick = e => {
  e.stopPropagation();
  const val = S._cal.selected || '';
  document.getElementById(S._cal.targetId).value = val;
  updateDateBtn(S._cal.targetId);
  document.getElementById('cal-pick').style.display = 'none';
  if (S._cal.targetId === 'proj-due') saveProjectDueDate(val);
};
// ── Color picker ───────────────────────────────────────────────
function openColorPicker(e, targetId, targetType) {
  const picker = document.getElementById('cpick');
  S._colorTarget = {id: targetId, type: targetType};
  picker.innerHTML = CARD_COLORS.map(c =>
    c ? '<div class="csw" data-c="' + c + '" style="background:' + c + '"></div>'
      : '<div class="csw csw-none" data-c=""></div>'
  ).join('');
  picker.querySelectorAll('.csw').forEach(sw => {
    sw.onclick = async ev => {
      ev.stopPropagation();
      picker.style.display = 'none';
      const color = sw.dataset.c || null;
      try {
        if (S._colorTarget.type === 'project') {
          const u = await api('PUT', '/api/projects/' + S._colorTarget.id, {color});
          S.projects = S.projects.map(p => p.id===u.id ? u : p);
        } else {
          const u = await api('PUT', '/api/groups/' + S._colorTarget.id, {color});
          S.groups = S.groups.map(g => g.id===u.id ? u : g);
        }
        renderList();
      } catch(err) { toast(err.message); }
    };
  });
  const rect = e.target.getBoundingClientRect();
  picker.style.left = Math.min(rect.left, window.innerWidth-155) + 'px';
  picker.style.top  = (rect.bottom + 5) + 'px';
  picker.style.display = 'grid';
}
document.addEventListener('click', () => {
  document.getElementById('cpick').style.display='none';
  document.getElementById('cal-pick').style.display='none';
});

// ── Group CRUD ─────────────────────────────────────────────────
function openAddGroup() {
  S._editGrpId = null;
  document.getElementById('grp-title').textContent = 'New Group';
  document.getElementById('g-name').value = '';
  openModal('grp');
  setTimeout(() => document.getElementById('g-name').focus(), 120);
}

function openEditGroup(gid) {
  const g = S.groups.find(x => x.id===gid); if (!g) return;
  S._editGrpId = gid;
  document.getElementById('grp-title').textContent = 'Rename Group';
  document.getElementById('g-name').value = g.name;
  openModal('grp');
  setTimeout(() => document.getElementById('g-name').focus(), 120);
}

document.getElementById('grp-save').onclick = async () => {
  const name = document.getElementById('g-name').value.trim();
  if (!name) { toast('Group name is required.'); return; }
  try {
    if (S._editGrpId) {
      const u = await api('PUT', '/api/groups/' + S._editGrpId, {name});
      S.groups = S.groups.map(g => g.id===u.id ? u : g);
    } else {
      const u = await api('POST', '/api/groups', {name});
      S.groups.push(u);
    }
    closeModal('grp'); renderList();
  } catch(e) { toast(e.message); }
};

function renderDetail() {
  const el = document.getElementById('detail');
  if (!S.sel) {
    el.innerHTML = '<div class="nosel"><div class="ic">&#128203;</div><p>Select a project to view details</p></div>';
    return;
  }
  const p = S.projects.find(x => x.id === S.sel);
  if (!p) { S.sel = null; renderDetail(); return; }
  const notes = (p.notes || []).slice().reverse();

  const noteCards = notes.map(n =>
    '<div class="note-card">'
    + '<div class="note-ts">' + fmtTs(n.timestamp) + '</div>'
    + '<div class="note-txt">' + esc(n.text) + '</div>'
    + '</div>'
  ).join('');

  const pct = p.status === 'Completed' ? 100 : (p.progress || 0);
  const grpOpts = '<option value="">Ungrouped</option>'
    + S.groups.slice().sort((a,b)=>a.name.localeCompare(b.name)).map(g =>
        '<option value="' + g.id + '"' + (g.id===p.group_id?' selected':'') + '>' + esc(g.name) + '</option>'
      ).join('');
  el.innerHTML =
    '<div class="dh"><h1 class="dn">' + esc(p.name) + '</h1>' + badge(p.status) + '</div>'
    + '<div class="grp-sel-row">'
    +   '<span class="grp-sel-lbl">&#128193; Group</span>'
    +   '<select id="grp-sel">' + grpOpts + '</select>'
    + '</div>'
    + (p.description ? '<div class="ddesc">' + esc(p.description) + '</div>' : '<div style="margin-bottom:20px"></div>')
    + '<div class="prog-sec">'
    +   '<div class="prog-half">'
    +     '<div class="sec" style="margin-bottom:10px">Progress</div>'
    +     '<div class="prog-row">'
    +       '<div class="prog-input-wrap">'
    +         '<input type="number" id="prog-input" min="0" max="100" value="' + pct + '" />'
    +         '<span>%</span>'
    +       '</div>'
    +       '<div class="prog-big-wrap"><div class="prog-big-fill" id="prog-big" style="width:' + pct + '%"></div></div>'
    +     '</div>'
    +   '</div>'
    +   '<div class="prog-half">'
    +     '<div class="sec" style="margin-bottom:10px">Due Date</div>'
    +     '<button type="button" class="btn btn-s date-btn" id="proj-due-btn" style="width:100%">Select date\u2026</button>'
    +     '<input type="hidden" id="proj-due" value="' + (p.due_date||'') + '" />'
    +   '</div>'
    + '</div>'
    + renderTasks(p)
    + '<div class="actions">'
    +   '<button class="btn btn-p" id="addNoteBtn">+ Add Note</button>'
    +   '<button class="btn btn-s" id="chgStatusBtn">Change Status</button>'
    +   (p.status !== 'Completed' ? '<button class="btn btn-ok" id="completeBtn">&#10003; Mark Complete</button>' : '')
    +   '<button class="btn btn-s" id="editProjBtn">Edit</button>'
    +   '<button class="btn btn-d" id="delBtn">Delete</button>'
    + '</div>'
    + '<div class="cb" id="delBanner"><p>Delete this project? This cannot be undone.</p>'
    +   '<div style="display:flex;gap:8px;flex-shrink:0">'
    +   '<button class="btn btn-s btn-sm" id="cancelDelBtn">Cancel</button>'
    +   '<button class="btn btn-sm" style="background:var(--red);color:#fff" id="confirmDelBtn">Delete</button>'
    +   '</div></div>'
    + '<div class="sec" style="margin-bottom:12px">Conversation History</div>'
    + (notes.length ? noteCards : '<p style="font-size:13px;color:var(--sub)">No notes yet. Add the first update above.</p>');

  // Bind detail buttons
  updateDateBtn('proj-due');
  document.getElementById('proj-due-btn').onclick = e => openCalPicker(e, 'proj-due');
  const progInput = document.getElementById('prog-input');
  progInput.oninput = () => {
    const v = Math.min(100, Math.max(0, +progInput.value || 0));
    document.getElementById('prog-big').style.width = v + '%';
  };
  progInput.onchange = async () => {
    const v = Math.min(100, Math.max(0, Math.round(+progInput.value || 0)));
    progInput.value = v;
    document.getElementById('prog-big').style.width = v + '%';
    try {
      const u = await api('PUT', '/api/projects/' + S.sel, {progress: v});
      S.projects = S.projects.map(q => q.id === u.id ? u : q);
      renderList();
    } catch(e) { toast(e.message); }
  };
  document.getElementById('grp-sel').onchange = async function() {
    const group_id = this.value || null;
    try {
      const u = await api('PUT', '/api/projects/' + S.sel, {group_id});
      S.projects = S.projects.map(q => q.id === u.id ? u : q);
      renderList(); toast('Group updated.');
    } catch(e) { toast(e.message); }
  };
  document.getElementById('addNoteBtn').onclick = () => { document.getElementById('n-text').value=''; openModal('note'); };
  document.getElementById('chgStatusBtn').onclick = () => openStatus();
  const cb = document.getElementById('completeBtn');
  if (cb) cb.onclick = () => markComplete();
  document.getElementById('editProjBtn').onclick = () => openEditProj();
  document.getElementById('delBtn').onclick = () => document.getElementById('delBanner').classList.add('show');
  document.getElementById('cancelDelBtn').onclick = () => document.getElementById('delBanner').classList.remove('show');
  document.getElementById('confirmDelBtn').onclick = () => deleteProj();
  bindTasks(p);
}

function renderTasks(p) {
  const tasks = p.tasks || [];
  const pending = tasks.filter(t => !t.done);
  const done    = tasks.filter(t =>  t.done);
  const today   = new Date().toISOString().split('T')[0];

  const peopleOpts = '<option value="">Unassigned</option>'
    + S.people.slice().sort((a,b)=>a.name.localeCompare(b.name))
        .map(p => '<option value="' + p.id + '">' + esc(p.name) + '</option>').join('');

  const pendingHtml = pending.map(t => {
    const overdue = t.due && t.due < today;
    const assignee = t.assignee_id ? S.people.find(x=>x.id===t.assignee_id) : null;
    const bg = assignee ? avColor(assignee.name) : '#C7C7CC';
    const lbl = assignee ? initials(assignee.name) : '+';
    const title = assignee ? assignee.name : 'Assign person';
    const avatarHtml = '<div style="position:relative;display:inline-flex;flex-shrink:0" title="' + esc(title) + '">'
      + '<div style="width:22px;height:22px;border-radius:50%;background:' + bg + ';color:#fff;font-size:8px;font-weight:700;display:flex;align-items:center;justify-content:center;cursor:pointer;margin-top:1px">' + lbl + '</div>'
      + '<select class="task-assignee-sel" data-tid="' + t.id + '" style="position:absolute;inset:0;opacity:0;cursor:pointer;width:100%;height:100%">'
      + peopleOpts.replace('value="' + (t.assignee_id||'') + '"', 'value="' + (t.assignee_id||'') + '" selected')
      + '</select>'
      + '</div>';
    return '<div class="task-item" data-tid="' + t.id + '">'
      + avatarHtml
      + '<input type="checkbox" class="task-cb" data-tid="' + t.id + '" />'
      + '<div class="task-body">'
      +   '<div class="task-txt">' + esc(t.text) + '</div>'
      +   (t.due ? '<div class="task-due' + (overdue ? ' overdue' : '') + '">'
            + (overdue ? '&#9888; Overdue &middot; ' : 'Due: ') + fmtDate(t.due) + '</div>' : '')
      + '</div>'
      + '<button class="task-edit-btn" data-tid="' + t.id + '" title="Edit" style="background:none;border:none;cursor:pointer;font-size:12px;color:var(--sub);padding:2px 4px;opacity:0;transition:opacity var(--tr)">&#9998;</button>'
      + '<button class="task-del" data-tid="' + t.id + '" title="Delete">&#10005;</button>'
      + '</div>';
  }).join('');

  const doneHtml = done.map(t =>
    '<div class="task-item">'
    + '<input type="checkbox" class="task-cb" data-tid="' + t.id + '" checked />'
    + '<div class="task-body">'
    + '<div class="task-txt done">' + esc(t.text) + '</div>'
    + (t.completed_at ? '<div class="task-due">Completed: ' + fmtTs(t.completed_at) + '</div>' : '')
    + '</div>'
    + '</div>'
  ).join('');

  return '<div class="task-sec">'
    + '<span class="sec">Tasks</span>'
    + '<div class="task-cols">'
    + '<div class="task-col">'
    +   '<div class="task-col-hdr">'
    +     '<span class="task-col-title">To Do (' + pending.length + ')</span>'
    +     '<button class="btn-g btn-sm" id="addTaskBtn">+ Add</button>'
    +   '</div>'
    +   '<div class="task-add-form" id="taskForm">'
    +     '<input type="text" id="task-inp" placeholder="Task description&hellip;" />'
    +     '<button type="button" class="btn btn-s btn-sm date-btn" id="task-due-btn">Select date&hellip;</button>'
    +     '<input type="hidden" id="task-due" />'
    +     '<select id="task-assignee"><option value="">Unassigned</option>'
    +     S.people.slice().sort((a,b)=>a.name.localeCompare(b.name)).map(p=>'<option value="'+p.id+'">'+esc(p.name)+'</option>').join('')
    +     '</select>'
    +     '<div class="form-btns">'
    +       '<button class="btn btn-s btn-sm" id="cancelTask">Cancel</button>'
    +       '<button class="btn btn-p btn-sm" id="saveTask">Add Task</button>'
    +     '</div>'
    +   '</div>'
    +   '<div class="task-list">'
    +   (pending.length ? pendingHtml : '<p style="font-size:12px;color:var(--sub);padding:6px 0">No pending tasks.</p>')
    +   '</div>'
    + '</div>'
    + '<div class="task-col">'
    +   '<div class="task-col-hdr"><span class="task-col-title">Completed (' + done.length + ')</span></div>'
    +   '<div class="task-list">'
    +   (done.length ? doneHtml : '<p style="font-size:12px;color:var(--sub);padding:6px 0">None yet.</p>')
    +   '</div>'
    + '</div>'
    + '</div></div>';
}

function bindTasks(p) {
  const addBtn    = document.getElementById('addTaskBtn');
  const form      = document.getElementById('taskForm');
  const cancelBtn = document.getElementById('cancelTask');
  const saveBtn   = document.getElementById('saveTask');

  addBtn.onclick = () => {
    document.getElementById('task-inp').value = '';
    document.getElementById('task-due').value = '';
    updateDateBtn('task-due');
    form.style.display = 'block';
    document.getElementById('task-inp').focus();
  };
  cancelBtn.onclick = () => { form.style.display = 'none'; };
  const dueBtnEl = document.getElementById('task-due-btn');
  if (dueBtnEl) dueBtnEl.onclick = e => openCalPicker(e, 'task-due');

  saveBtn.onclick = async () => {
    const text = document.getElementById('task-inp').value.trim();
    const due  = document.getElementById('task-due').value || null;
    const assignee_id = document.getElementById('task-assignee').value || null;
    if (!text) { toast('Enter a task description.'); return; }
    try {
      const u = await api('POST', '/api/projects/' + S.sel + '/tasks', {text, due, assignee_id});
      S.projects = S.projects.map(q => q.id === u.id ? u : q);
      render();
    } catch(e) { toast(e.message); }
  };

  document.querySelectorAll('.task-cb').forEach(cb => {
    cb.onchange = async () => {
      try {
        const u = await api('PUT', '/api/projects/' + S.sel + '/tasks/' + cb.dataset.tid, {done: cb.checked});
        S.projects = S.projects.map(q => q.id === u.id ? u : q);
        render();
      } catch(e) { toast(e.message); cb.checked = !cb.checked; }
    };
  });

  document.querySelectorAll('.task-del').forEach(btn => {
    btn.onclick = async () => {
      try {
        const u = await api('DELETE', '/api/projects/' + S.sel + '/tasks/' + btn.dataset.tid);
        S.projects = S.projects.map(q => q.id === u.id ? u : q);
        render();
      } catch(e) { toast(e.message); }
    };
  });

  document.querySelectorAll('.task-assignee-sel').forEach(sel => {
    sel.onchange = async () => {
      const assignee_id = sel.value || null;
      try {
        const u = await api('PUT', '/api/projects/' + S.sel + '/tasks/' + sel.dataset.tid, {assignee_id});
        S.projects = S.projects.map(q => q.id === u.id ? u : q);
      } catch(e) { toast(e.message); }
    };
  });

  document.querySelectorAll('.task-edit-btn').forEach(btn => {
    btn.onclick = () => openEditTask(btn.dataset.tid);
  });
}

// ── Edit Task modal ────────────────────────────────────────────
function openEditTask(tid) {
  const p = S.projects.find(x => x.id === S.sel); if (!p) return;
  const t = (p.tasks || []).find(x => x.id === tid); if (!t) return;
  S._editTaskId = tid;
  document.getElementById('et-text').value = t.text;
  document.getElementById('et-due').value = t.due || '';
  updateDateBtn('et-due');
  const sel = document.getElementById('et-assignee');
  sel.innerHTML = '<option value="">Unassigned</option>'
    + S.people.slice().sort((a,b)=>a.name.localeCompare(b.name))
        .map(x => '<option value="' + x.id + '"' + (x.id===t.assignee_id?' selected':'') + '>' + esc(x.name) + '</option>').join('');
  openModal('task');
  setTimeout(() => {
    document.getElementById('et-text').focus();
    document.getElementById('et-due-btn').onclick = e => openCalPicker(e, 'et-due');
  }, 120);
}

document.getElementById('et-save').onclick = async () => {
  const text = document.getElementById('et-text').value.trim();
  const due  = document.getElementById('et-due').value || null;
  const assignee_id = document.getElementById('et-assignee').value || null;
  if (!text) { toast('Task text is required.'); return; }
  try {
    const u = await api('PUT', '/api/projects/' + S.sel + '/tasks/' + S._editTaskId, {text, due, assignee_id});
    S.projects = S.projects.map(q => q.id === u.id ? u : q);
    closeModal('task'); render();
  } catch(e) { toast(e.message); }
};

// ── Global events ──────────────────────────────────────────────
document.getElementById('list').addEventListener('click', e => {
  const c = e.target.closest('.card');
  if (c) { S.sel = c.dataset.id; render(); }
});

document.querySelectorAll('.ftab').forEach(b => {
  b.onclick = () => {
    document.querySelectorAll('.ftab').forEach(x => x.classList.remove('on'));
    b.classList.add('on'); S.filter = b.dataset.f; renderList();
  };
});

document.getElementById('q').oninput = e => { S.q = e.target.value; renderList(); };
document.getElementById('newBtn').onclick = () => openAddProj();
document.getElementById('settingsBtn').onclick = () => openSettings();

document.addEventListener('keydown', e => {
  if (e.key === 'Escape') document.querySelectorAll('.mbd.open').forEach(m => m.classList.remove('open'));
  if (!e.target.matches('input,textarea,select')) {
    if (e.key === 'n') openAddProj();
    if (e.key === 'u' && S.sel) { document.getElementById('n-text').value=''; openModal('note'); }
  }
});

document.querySelectorAll('[data-close]').forEach(b => {
  b.onclick = () => closeModal(b.dataset.close);
});

document.querySelectorAll('.mbd').forEach(m => {
  m.onclick = e => { if (e.target === m) m.classList.remove('open'); };
});

// ── Modal helpers ──────────────────────────────────────────────
function openModal(k) { document.getElementById('m-'+k).classList.add('open'); }
function closeModal(k) { document.getElementById('m-'+k).classList.remove('open'); }

// ── Add/Edit Project ───────────────────────────────────────────
function populateGroupSelect(selectedId) {
  const sel = document.getElementById('p-group');
  sel.innerHTML = '<option value="">None (Ungrouped)</option>'
    + S.groups.slice().sort((a,b)=>a.name.localeCompare(b.name)).map(g =>
        '<option value="' + g.id + '"' + (g.id===selectedId?' selected':'') + '>' + esc(g.name) + '</option>'
      ).join('');
}

function openAddProj() {
  S.editId = null;
  document.getElementById('proj-title').textContent = 'New Project';
  document.getElementById('p-name').value = '';
  document.getElementById('p-desc').value = '';
  document.getElementById('p-status').innerHTML = '<option>Active</option><option>On Hold</option>';
  populateGroupSelect(null);
  openModal('proj');
  setTimeout(() => document.getElementById('p-name').focus(), 120);
}

function openEditProj() {
  const p = S.projects.find(x => x.id === S.sel); if (!p) return;
  S.editId = p.id;
  document.getElementById('proj-title').textContent = 'Edit Project';
  document.getElementById('p-name').value = p.name;
  document.getElementById('p-desc').value = p.description || '';
  document.getElementById('p-status').innerHTML = '<option>Active</option><option>On Hold</option><option>Completed</option><option>Archived</option>';
  document.getElementById('p-status').value = p.status;
  populateGroupSelect(p.group_id || null);
  openModal('proj');
  setTimeout(() => document.getElementById('p-name').focus(), 120);
}

document.getElementById('proj-save').onclick = async () => {
  const name = document.getElementById('p-name').value.trim();
  const desc = document.getElementById('p-desc').value.trim();
  const status = document.getElementById('p-status').value;
  const group_id = document.getElementById('p-group').value || null;
  if (!name) { toast('Project name is required.'); return; }
  try {
    if (S.editId) {
      const u = await api('PUT', '/api/projects/' + S.editId, {name, description:desc, status, group_id});
      S.projects = S.projects.map(p => p.id === u.id ? u : p);
    } else {
      if (S.projects.some(p => p.name === name)) { toast('A project with that name already exists.'); return; }
      const u = await api('POST', '/api/projects', {name, description:desc, status, group_id});
      S.projects.push(u); S.sel = u.id;
    }
    closeModal('proj'); render();
  } catch(e) { toast(e.message); }
};

// ── Note ───────────────────────────────────────────────────────
document.getElementById('note-save').onclick = async () => {
  const text = document.getElementById('n-text').value.trim();
  if (!text) { toast('Note text is required.'); return; }
  try {
    const u = await api('POST', '/api/projects/' + S.sel + '/notes', {text});
    S.projects = S.projects.map(p => p.id === u.id ? u : p);
    document.getElementById('n-text').value = '';
    closeModal('note'); render(); toast('Note added.');
  } catch(e) { toast(e.message); }
};

document.getElementById('m-note').addEventListener('transitionend', function() {
  if (this.classList.contains('open')) document.getElementById('n-text').focus();
});

// ── Change Status ──────────────────────────────────────────────
function openStatus() {
  const p = S.projects.find(x => x.id === S.sel); if (!p) return;
  document.getElementById('s-status').value = p.status;
  document.getElementById('s-note').value = '';
  openModal('status');
}

document.getElementById('status-save').onclick = async () => {
  const status = document.getElementById('s-status').value;
  const note = document.getElementById('s-note').value.trim();
  try {
    let u = await api('PUT', '/api/projects/' + S.sel, {status});
    if (note) u = await api('POST', '/api/projects/' + S.sel + '/notes', {text: note});
    S.projects = S.projects.map(p => p.id === u.id ? u : p);
    closeModal('status'); render();
  } catch(e) { toast(e.message); }
};

// ── Mark Complete ──────────────────────────────────────────────
async function markComplete() {
  try {
    const u = await api('POST', '/api/projects/' + S.sel + '/complete');
    S.projects = S.projects.map(p => p.id === u.id ? u : p);
    render(); toast('Project marked as complete!');
  } catch(e) { toast(e.message); }
}

// ── Delete ─────────────────────────────────────────────────────
async function deleteProj() {
  try {
    await api('DELETE', '/api/projects/' + S.sel);
    S.projects = S.projects.filter(p => p.id !== S.sel);
    S.sel = null; render(); toast('Project deleted.');
  } catch(e) { toast(e.message); }
}

// ── People (global) ────────────────────────────────────────────
function renderPeopleList() {
  const el = document.getElementById('people-list');
  if (!S.people.length) { el.innerHTML = '<p style="font-size:13px;color:var(--sub)">No people added yet.</p>'; return; }
  el.innerHTML = S.people.slice().sort((a,b)=>a.name.localeCompare(b.name)).map(p =>
    '<div data-person-row="' + p.id + '" style="display:flex;align-items:center;gap:8px;padding:7px 0;border-bottom:1px solid var(--border)">'
    + '<div class="av" style="background:' + avColor(p.name) + ';flex-shrink:0">' + initials(p.name) + '</div>'
    + '<div style="flex:1;min-width:0">'
    +   '<div class="person-view-' + p.id + '" style="display:flex;align-items:center;gap:6px">'
    +     '<span style="font-size:13px;font-weight:500">' + esc(p.name) + '</span>'
    +     (p.email ? '<span style="font-size:11px;color:var(--sub)">&middot; ' + esc(p.email) + '</span>' : '')
    +   '</div>'
    +   '<div class="person-edit-' + p.id + '" style="display:none;gap:4px;align-items:center">'
    +     '<input class="person-name-inp" data-pid="' + p.id + '" value="' + esc(p.name) + '" style="padding:3px 7px;font-size:13px;width:140px" />'
    +     '<button class="btn btn-p btn-sm person-save" data-pid="' + p.id + '">Save</button>'
    +     '<button class="btn btn-s btn-sm person-cancel" data-pid="' + p.id + '">Cancel</button>'
    +   '</div>'
    + '</div>'
    + '<button class="btn btn-s btn-sm person-edit-btn" data-pid="' + p.id + '">Edit</button>'
    + '<button class="btn btn-d btn-sm" data-del-person="' + p.id + '">Remove</button>'
    + '</div>'
  ).join('');

  el.querySelectorAll('.person-edit-btn').forEach(btn => {
    btn.onclick = () => {
      const pid = btn.dataset.pid;
      el.querySelector('.person-view-' + pid).style.display = 'none';
      const editRow = el.querySelector('.person-edit-' + pid);
      editRow.style.display = 'flex';
      editRow.querySelector('.person-name-inp').focus();
    };
  });

  el.querySelectorAll('.person-cancel').forEach(btn => {
    btn.onclick = () => {
      const pid = btn.dataset.pid;
      el.querySelector('.person-view-' + pid).style.display = '';
      el.querySelector('.person-edit-' + pid).style.display = 'none';
    };
  });

  el.querySelectorAll('.person-save').forEach(btn => {
    btn.onclick = async () => {
      const pid = btn.dataset.pid;
      const name = el.querySelector('.person-name-inp[data-pid="' + pid + '"]').value.trim();
      if (!name) { toast('Name is required.'); return; }
      try {
        const u = await api('PUT', '/api/people/' + pid, {name});
        S.people = S.people.map(x => x.id === u.id ? u : x);
        renderPeopleList();
      } catch(e) { toast(e.message); }
    };
  });

  el.querySelectorAll('[data-del-person]').forEach(btn => {
    btn.onclick = async () => {
      const pid = btn.dataset.delPerson;
      if (!confirm('Remove ' + (S.people.find(x=>x.id===pid)||{}).name + '?')) return;
      try {
        await api('DELETE', '/api/people/' + pid);
        S.people = S.people.filter(x => x.id !== pid);
        renderPeopleList();
      } catch(e) { toast(e.message); }
    };
  });
}

document.getElementById('peopleBtn').onclick = () => { renderPeopleList(); openModal('people'); };

document.getElementById('pf-open').onclick = () => {
  document.getElementById('pf-name').value = '';
  document.getElementById('pf-email').value = '';
  document.getElementById('person-form').style.display = 'block';
  document.getElementById('pf-open').style.display = 'none';
  setTimeout(() => document.getElementById('pf-name').focus(), 60);
};

document.getElementById('pf-cancel').onclick = () => {
  document.getElementById('person-form').style.display = 'none';
  document.getElementById('pf-open').style.display = '';
};

document.getElementById('pf-save').onclick = async () => {
  const name = document.getElementById('pf-name').value.trim();
  const email = document.getElementById('pf-email').value.trim();
  if (!name) { toast('Name is required.'); return; }
  try {
    const p = await api('POST', '/api/people', {name, email});
    S.people.push(p);
    document.getElementById('person-form').style.display = 'none';
    document.getElementById('pf-open').style.display = '';
    renderPeopleList();
    toast(name + ' added.');
  } catch(e) { toast(e.message); }
};

// ── Settings ───────────────────────────────────────────────────
function openSettings() {
  document.getElementById('cfg-h').value = S.settings.reminder_hour ?? 17;
  document.getElementById('cfg-m').value = S.settings.reminder_minute ?? 0;
  openModal('cfg');
}

document.getElementById('cfg-save').onclick = async () => {
  const h = parseInt(document.getElementById('cfg-h').value, 10);
  const m = parseInt(document.getElementById('cfg-m').value, 10);
  if (isNaN(h)||isNaN(m)||h<0||h>23||m<0||m>59) { toast('Enter a valid time (0-23 : 0-59).'); return; }
  try {
    S.settings = await api('PUT', '/api/settings', {reminder_hour:h, reminder_minute:m});
    closeModal('cfg');
    toast('Reminder set for ' + String(h).padStart(2,'0') + ':' + String(m).padStart(2,'0'));
  } catch(e) { toast(e.message); }
};

// ── Toast ──────────────────────────────────────────────────────
let _tt;
function toast(msg) {
  const el = document.getElementById('toast');
  el.textContent = msg; el.classList.add('show');
  clearTimeout(_tt); _tt = setTimeout(() => el.classList.remove('show'), 2800);
}

boot();
</script>
</body>
</html>"""


# ─── Data helpers ─────────────────────────────────────────────────────────────

def load_json(path, default):
    if os.path.exists(path):
        try:
            with open(path, encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def migrate_projects(projects):
    for i, p in enumerate(projects):
        if "id" not in p:
            p["id"] = str(uuid.uuid4())
        if "team_members" not in p:
            p["team_members"] = []
        if "progress" not in p:
            p["progress"] = 0
        if "tasks" not in p:
            p["tasks"] = []
        if "group_id" not in p:
            p["group_id"] = None
        if "color" not in p:
            p["color"] = None
        if "order" not in p:
            p["order"] = i
    return projects


def migrate_groups(groups):
    for i, g in enumerate(groups):
        if "id" not in g:
            g["id"] = str(uuid.uuid4())
        if "color" not in g:
            g["color"] = None
        if "collapsed" not in g:
            g["collapsed"] = False
        if "order" not in g:
            g["order"] = i
    return groups


# ─── Project store (thread-safe) ──────────────────────────────────────────────

class ProjectStore:
    def __init__(self):
        self.lock = threading.Lock()
        raw = load_json(DATA_FILE, {"projects": [], "groups": [], "people": []})
        if isinstance(raw, list):          # migrate old format
            raw = {"projects": raw, "groups": [], "people": []}
        self.projects = migrate_projects(raw.get("projects", []))
        self.groups   = migrate_groups(raw.get("groups", []))
        self.people   = raw.get("people", [])
        self._persist()
        s = load_json(SETTINGS_FILE, {})
        self.settings = {
            "reminder_hour":   s.get("reminder_hour", 17),
            "reminder_minute": s.get("reminder_minute", 0),
        }

    def _persist(self):
        save_json(DATA_FILE, {"projects": self.projects, "groups": self.groups, "people": self.people})

    def save(self):
        self._persist()
        save_json(SETTINGS_FILE, self.settings)

    def find(self, pid):
        return next((p for p in self.projects if p["id"] == pid), None)

    def find_group(self, gid):
        return next((g for g in self.groups if g["id"] == gid), None)

    def find_person(self, pid):
        return next((p for p in self.people if p["id"] == pid), None)


# ─── HTTP handler ─────────────────────────────────────────────────────────────

class Handler(http.server.BaseHTTPRequestHandler):
    store: ProjectStore = None  # set in main()

    def log_message(self, *_):
        pass

    def send_json(self, code, data):
        body = json.dumps(data, default=str).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def read_json(self):
        n = int(self.headers.get("Content-Length", 0))
        return json.loads(self.rfile.read(n)) if n else {}

    def path_parts(self):
        return urlparse(self.path).path.strip("/").split("/")

    # ── GET ──────────────────────────────────────────────────────
    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            body = HTML_PAGE.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif path == "/api/projects":
            with self.store.lock:
                self.send_json(200, {"projects": self.store.projects, "groups": self.store.groups, "people": self.store.people, "settings": self.store.settings})
        elif path == "/api/settings":
            with self.store.lock:
                self.send_json(200, self.store.settings)
        else:
            self.send_json(404, {"error": "Not found"})

    # ── POST ─────────────────────────────────────────────────────
    def do_POST(self):
        pts = self.path_parts()
        body = self.read_json()

        # POST /api/projects
        if pts == ["api", "projects"]:
            name = (body.get("name") or "").strip()
            if not name:
                return self.send_json(400, {"error": "Name is required"})
            now = datetime.now().isoformat()
            max_order = max((p.get("order", 0) for p in self.store.projects), default=-1)
            project = {
                "id": str(uuid.uuid4()),
                "name": name,
                "description": (body.get("description") or "").strip(),
                "status": body.get("status", "Active"),
                "created": now,
                "last_updated": now,
                "notes": [],
                "team_members": [],
                "tasks": [],
                "progress": 0,
                "group_id": body.get("group_id") or None,
                "color": None,
                "order": max_order + 1,
            }
            with self.store.lock:
                self.store.projects.append(project)
                self.store.save()
            self.send_json(201, project)

        # POST /api/projects/<id>/notes
        elif len(pts) == 4 and pts[:2] == ["api", "projects"] and pts[3] == "notes":
            text = (body.get("text") or "").strip()
            if not text:
                return self.send_json(400, {"error": "Note text is required"})
            with self.store.lock:
                p = self.store.find(pts[2])
                if not p:
                    return self.send_json(404, {"error": "Not found"})
                now = datetime.now().isoformat()
                p.setdefault("notes", []).append({"timestamp": now, "text": text})
                p["last_updated"] = now
                self.store.save()
                self.send_json(200, p)

        # POST /api/projects/<id>/tasks
        elif len(pts) == 4 and pts[:2] == ["api", "projects"] and pts[3] == "tasks":
            text = (body.get("text") or "").strip()
            if not text:
                return self.send_json(400, {"error": "Task text is required"})
            with self.store.lock:
                p = self.store.find(pts[2])
                if not p:
                    return self.send_json(404, {"error": "Not found"})
                task = {
                    "id": str(uuid.uuid4()),
                    "text": text,
                    "due": body.get("due") or None,
                    "done": False,
                    "completed_at": None,
                    "assignee_id": body.get("assignee_id") or None,
                }
                p.setdefault("tasks", []).append(task)
                p["last_updated"] = datetime.now().isoformat()
                self.store.save()
                self.send_json(200, p)

        # POST /api/projects/<id>/move
        elif len(pts) == 4 and pts[:2] == ["api", "projects"] and pts[3] == "move":
            direction = body.get("direction", "dn")
            with self.store.lock:
                p = self.store.find(pts[2])
                if not p:
                    return self.send_json(404, {"error": "Not found"})
                siblings = sorted(
                    [x for x in self.store.projects if x.get("group_id") == p.get("group_id")],
                    key=lambda x: x.get("order", 0)
                )
                idx = next((i for i, x in enumerate(siblings) if x["id"] == p["id"]), -1)
                if direction == "up" and idx > 0:
                    other = siblings[idx - 1]
                elif direction == "dn" and idx < len(siblings) - 1:
                    other = siblings[idx + 1]
                else:
                    return self.send_json(200, [p])
                p["order"], other["order"] = other.get("order", idx - 1), p.get("order", idx)
                self.store._persist()
                self.send_json(200, [p, other])

        # POST /api/people
        elif pts == ["api", "people"]:
            name = (body.get("name") or "").strip()
            if not name:
                return self.send_json(400, {"error": "Name is required"})
            with self.store.lock:
                person = {"id": str(uuid.uuid4()), "name": name, "email": (body.get("email") or "").strip() or None}
                self.store.people.append(person)
                self.store._persist()
                self.send_json(201, person)

        # POST /api/groups
        elif pts == ["api", "groups"]:
            name = (body.get("name") or "").strip()
            if not name:
                return self.send_json(400, {"error": "Name is required"})
            with self.store.lock:
                max_order = max((g.get("order", 0) for g in self.store.groups), default=-1)
                grp = {"id": str(uuid.uuid4()), "name": name, "color": None,
                       "collapsed": False, "order": max_order + 1}
                self.store.groups.append(grp)
                self.store._persist()
                self.send_json(201, grp)

        # POST /api/projects/<id>/complete
        elif len(pts) == 4 and pts[:2] == ["api", "projects"] and pts[3] == "complete":
            with self.store.lock:
                p = self.store.find(pts[2])
                if not p:
                    return self.send_json(404, {"error": "Not found"})
                now = datetime.now().isoformat()
                p["status"] = "Completed"
                p["last_updated"] = now
                p.setdefault("notes", []).append({"timestamp": now, "text": "Project marked as completed."})
                self.store.save()
                self.send_json(200, p)

        else:
            self.send_json(404, {"error": "Not found"})

    # ── PUT ──────────────────────────────────────────────────────
    def do_PUT(self):
        pts = self.path_parts()
        body = self.read_json()

        # PUT /api/projects/<id>
        if len(pts) == 3 and pts[:2] == ["api", "projects"]:
            with self.store.lock:
                p = self.store.find(pts[2])
                if not p:
                    return self.send_json(404, {"error": "Not found"})
                if "name" in body:
                    p["name"] = body["name"].strip()
                if "description" in body:
                    p["description"] = body["description"]
                if "status" in body:
                    p["status"] = body["status"]
                if "progress" in body:
                    p["progress"] = max(0, min(100, int(body["progress"])))
                if "color" in body:
                    p["color"] = body["color"] or None
                if "group_id" in body:
                    p["group_id"] = body["group_id"] or None
                if "due_date" in body:
                    p["due_date"] = body["due_date"] or None
                if "order" in body:
                    p["order"] = int(body["order"])
                p["last_updated"] = datetime.now().isoformat()
                self.store.save()
                self.send_json(200, p)

        # PUT /api/projects/<id>/members
        elif len(pts) == 4 and pts[:2] == ["api", "projects"] and pts[3] == "members":
            with self.store.lock:
                p = self.store.find(pts[2])
                if not p:
                    return self.send_json(404, {"error": "Not found"})
                p["team_members"] = body.get("members", [])
                p["last_updated"] = datetime.now().isoformat()
                self.store.save()
                self.send_json(200, p)

        # PUT /api/groups/<id>
        elif len(pts) == 3 and pts[:2] == ["api", "groups"]:
            with self.store.lock:
                g = self.store.find_group(pts[2])
                if not g:
                    return self.send_json(404, {"error": "Not found"})
                if "name" in body:
                    g["name"] = body["name"].strip()
                if "color" in body:
                    g["color"] = body["color"] or None
                if "collapsed" in body:
                    g["collapsed"] = bool(body["collapsed"])
                if "order" in body:
                    g["order"] = int(body["order"])
                self.store._persist()
                self.send_json(200, g)

        # PUT /api/people/<id>
        elif len(pts) == 3 and pts[:2] == ["api", "people"]:
            with self.store.lock:
                person = self.store.find_person(pts[2])
                if not person:
                    return self.send_json(404, {"error": "Not found"})
                if "name" in body:
                    person["name"] = body["name"].strip()
                if "email" in body:
                    person["email"] = (body["email"] or "").strip() or None
                self.store._persist()
                self.send_json(200, person)

        # PUT /api/projects/<id>/tasks/<tid>
        elif len(pts) == 5 and pts[:2] == ["api", "projects"] and pts[3] == "tasks":
            with self.store.lock:
                p = self.store.find(pts[2])
                if not p:
                    return self.send_json(404, {"error": "Not found"})
                task = next((t for t in p.get("tasks", []) if t["id"] == pts[4]), None)
                if not task:
                    return self.send_json(404, {"error": "Task not found"})
                if "done" in body:
                    task["done"] = bool(body["done"])
                    task["completed_at"] = datetime.now().isoformat() if body["done"] else None
                if "text" in body:
                    task["text"] = body["text"].strip()
                if "due" in body:
                    task["due"] = body["due"] or None
                if "assignee_id" in body:
                    task["assignee_id"] = body["assignee_id"] or None
                p["last_updated"] = datetime.now().isoformat()
                self.store.save()
                self.send_json(200, p)

        # PUT /api/settings
        elif pts == ["api", "settings"]:
            with self.store.lock:
                if "reminder_hour" in body:
                    self.store.settings["reminder_hour"] = int(body["reminder_hour"])
                if "reminder_minute" in body:
                    self.store.settings["reminder_minute"] = int(body["reminder_minute"])
                self.store.save()
                self.send_json(200, self.store.settings)

        else:
            self.send_json(404, {"error": "Not found"})

    # ── DELETE ───────────────────────────────────────────────────
    def do_DELETE(self):
        pts = self.path_parts()
        # DELETE /api/people/<id>
        if len(pts) == 3 and pts[:2] == ["api", "people"]:
            with self.store.lock:
                person = self.store.find_person(pts[2])
                if not person:
                    return self.send_json(404, {"error": "Not found"})
                self.store.people.remove(person)
                self.store._persist()
                self.send_json(200, {"ok": True})

        # DELETE /api/groups/<id>
        elif len(pts) == 3 and pts[:2] == ["api", "groups"]:
            with self.store.lock:
                g = self.store.find_group(pts[2])
                if not g:
                    return self.send_json(404, {"error": "Not found"})
                self.store.groups.remove(g)
                for p in self.store.projects:
                    if p.get("group_id") == pts[2]:
                        p["group_id"] = None
                self.store._persist()
                self.send_json(200, {"ok": True})

        # DELETE /api/projects/<id>
        elif len(pts) == 3 and pts[:2] == ["api", "projects"]:
            with self.store.lock:
                p = self.store.find(pts[2])
                if not p:
                    return self.send_json(404, {"error": "Not found"})
                self.store.projects.remove(p)
                self.store.save()
                self.send_json(200, {"ok": True})

        # DELETE /api/projects/<id>/tasks/<tid>
        elif len(pts) == 5 and pts[:2] == ["api", "projects"] and pts[3] == "tasks":
            with self.store.lock:
                p = self.store.find(pts[2])
                if not p:
                    return self.send_json(404, {"error": "Not found"})
                before = len(p.get("tasks", []))
                p["tasks"] = [t for t in p.get("tasks", []) if t["id"] != pts[4]]
                if len(p["tasks"]) == before:
                    return self.send_json(404, {"error": "Task not found"})
                p["last_updated"] = datetime.now().isoformat()
                self.store.save()
                self.send_json(200, p)

        else:
            self.send_json(404, {"error": "Not found"})


# ─── End-of-day reminder ──────────────────────────────────────────────────────

def reminder_loop(store: ProjectStore):
    reminded_today = None
    while True:
        time.sleep(30)
        try:
            now = datetime.now()
            today = date.today()
            with store.lock:
                rh = store.settings.get("reminder_hour", 17)
                rm = store.settings.get("reminder_minute", 0)
                active = [p for p in store.projects if p.get("status") == "Active"]
            if now.hour == rh and now.minute == rm and reminded_today != today and active:
                names = ", ".join(p["name"] for p in active[:3])
                if len(active) > 3:
                    names += f" +{len(active)-3} more"
                script = (
                    f'display notification "Time to update {len(active)} active project(s): {names}" '
                    f'with title "Project Manager" sound name "Glass"'
                )
                subprocess.run(["osascript", "-e", script], capture_output=True)
                reminded_today = today
        except Exception:
            pass


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    store = ProjectStore()
    Handler.store = store

    port = PORT
    server = None
    for _ in range(10):
        try:
            socketserver.TCPServer.allow_reuse_address = True
            server = socketserver.TCPServer(("127.0.0.1", port), Handler)
            break
        except OSError:
            port += 1
    if not server:
        print("Could not bind to a port. Is another instance running?")
        return

    threading.Thread(target=reminder_loop, args=(store,), daemon=True).start()

    url = f"http://127.0.0.1:{port}"
    print(f"Project Manager running at {url}")
    print("Press Ctrl+C to quit.")
    threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
