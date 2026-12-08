// Which copy of the drawing a new check or draw run reads.
'use strict';
const crypto = require('crypto');
const fs = require('fs');
const path = require('path');

function sha(file) { return crypto.createHash('sha256').update(fs.readFileSync(file)).digest('hex'); }

// project: { drawing: the project's current copy, original: the engineer's own file }. inputDir: the project's input
// folder. If the engineer's file still exists and its content differs from the copy, it is copied into
// <inputDir>/<runId>/<same file name> and that copy is returned. The engineer's file is only read. Earlier copies
// are never touched: runs made from them stay valid.
function currentDrawing(project, inputDir, runId) {
  const keep = { drawing: project.drawing, refreshed: false };
  try {
    if (!project.original || !fs.existsSync(project.original) || !fs.existsSync(project.drawing)) return keep;
    if (fs.statSync(project.original).size === fs.statSync(project.drawing).size && sha(project.original) === sha(project.drawing)) return keep;
    const dir = path.join(inputDir, runId);
    fs.mkdirSync(dir, { recursive: true });
    const copy = path.join(dir, path.basename(project.drawing));
    fs.copyFileSync(project.original, copy);
    return { drawing: copy, refreshed: true };
  } catch (e) { return keep; }
}

module.exports = { currentDrawing };
