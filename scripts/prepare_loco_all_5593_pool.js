/**
 * LOCO 기존 4,399장과 새 CVAT 검수본 1,194장을 하나의 라벨 풀로 합친다.
 *
 * 현재 PC의 Python 가상환경이 실행되지 않아 Node.js 기본 기능만 사용한다.
 * 자동 후보는 정답으로 사용하지 않고, 새 1,194장은 CVAT 최종 rectangle만
 * 변환한다. 기존 4,399장의 라벨은 내용 변경 없이 별도 파일로 복사한다.
 * 사람 검수 여부를 manifest에 남기며, 아직 Train/Validation/Test를 새로
 * 나누지 않았으므로 data.yaml이나 학습용 split은 생성하지 않는다.
 * 원본 이미지와 기존 라벨, CVAT export는 읽기만 한다.
 */

const fs = require('node:fs');
const path = require('node:path');

const ROOT = path.resolve(__dirname, '..');
const at = (relative) => path.join(ROOT, relative);
const EXISTING = at('data/processed/final_five_class/loco_full_train_v2/manifest.csv');
const REMAINING = at('data/processed/cvat_loco_remaining_1194/selected_manifest.csv');
const RAW_POOL = at('data/processed/final_six_class/loco_full_relabel_pool/manifest.csv');
const CVAT_DIR = at('data/processed/cvat_loco_remaining_1194');
const OUTPUT = at('data/processed/final_five_class/loco_all_5593_pool_v1');
const REPORT = at('reports/loco_all_5593_pool_v1.md');
const STATS = at('reports/loco_all_5593_pool_v1_class_statistics.csv');
const CLASSES = ['AMR', 'cart', 'forklift', 'palletjack', 'person'];
const TASK_BATCH = new Map([[11, 1], [12, 2], [13, 3]]);
const HUMAN_SOURCES = new Set(['human_review_v1', 'human_review_v2', 'cvat_remaining_1194']);

function fail(message) { throw new Error(message); }
function sourceKey(filename) { return path.resolve(filename).toLowerCase(); }

/** 쉼표와 큰따옴표가 들어간 실제 원본 경로를 보존하는 CSV 파서다. */
function parseCsv(text, filename) {
  const rows = [];
  let row = [], field = '', quoted = false;
  const input = text.replace(/^\uFEFF/, '');
  for (let i = 0; i < input.length; i++) {
    const ch = input[i];
    if (quoted) {
      if (ch === '"' && input[i + 1] === '"') { field += '"'; i++; }
      else if (ch === '"') quoted = false;
      else field += ch;
    } else if (ch === '"') quoted = true;
    else if (ch === ',') { row.push(field); field = ''; }
    else if (ch === '\n' || ch === '\r') {
      if (ch === '\r' && input[i + 1] === '\n') i++;
      row.push(field); field = '';
      if (row.some((value) => value !== '')) rows.push(row);
      row = [];
    } else field += ch;
  }
  if (quoted) fail(`닫히지 않은 CSV 따옴표: ${filename}`);
  if (row.length || field !== '') { row.push(field); rows.push(row); }
  const [header, ...records] = rows;
  if (!header) fail(`빈 CSV: ${filename}`);
  return records.map((values, index) => {
    if (values.length !== header.length) fail(`CSV 열 개수 불일치: ${filename}:${index + 2}`);
    return Object.fromEntries(header.map((name, column) => [name, values[column]]));
  });
}
function readCsv(filename) { return parseCsv(fs.readFileSync(filename, 'utf8'), filename); }
function csvValue(value) {
  const text = String(value);
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}
function writeCsv(filename, columns, records) {
  const lines = [columns.join(','), ...records.map((record) => columns.map((name) => csvValue(record[name])).join(','))];
  fs.writeFileSync(filename, '\uFEFF' + lines.join('\n') + '\n', 'utf8');
}

/** 좌표가 밖으로 나가거나 클래스 ID가 다른 라벨은 조용히 고치지 않고 중단한다. */
function validateYolo(lines, context) {
  const counts = Array(CLASSES.length).fill(0);
  lines.forEach((line, index) => {
    const parts = line.trim().split(/\s+/);
    if (parts.length !== 5) fail(`YOLO 필드 오류: ${context}:${index + 1}`);
    const cls = Number(parts[0]);
    const [cx, cy, width, height] = parts.slice(1).map(Number);
    if (!Number.isInteger(cls) || cls < 0 || cls >= CLASSES.length ||
        ![cx, cy, width, height].every(Number.isFinite)) {
      fail(`YOLO 클래스/숫자 오류: ${context}:${index + 1}`);
    }
    const tolerance = 1e-6;
    if (!(width > 0 && height > 0 && width <= 1 + tolerance && height <= 1 + tolerance &&
          cx - width / 2 >= -tolerance && cx + width / 2 <= 1 + tolerance &&
          cy - height / 2 >= -tolerance && cy + height / 2 <= 1 + tolerance)) {
      fail(`YOLO 좌표 오류: ${context}:${index + 1}`);
    }
    counts[cls]++;
  });
  return counts;
}

/** CVAT의 이미지 크기가 실제 JPEG 헤더와 일치하는지 확인한다. */
function jpegDimensions(filename) {
  const data = fs.readFileSync(filename);
  if (data[0] !== 0xff || data[1] !== 0xd8) fail(`JPEG 시작 마커 오류: ${filename}`);
  let offset = 2;
  while (offset + 9 < data.length) {
    if (data[offset] !== 0xff) fail(`JPEG 마커 오류: ${filename}`);
    while (data[offset] === 0xff) offset++;
    const marker = data[offset++];
    if (marker === 0xd8 || marker === 0x01 || (marker >= 0xd0 && marker <= 0xd7)) continue;
    if (marker === 0xd9 || marker === 0xda) break;
    const size = data.readUInt16BE(offset);
    if (size < 2 || offset + size > data.length) fail(`JPEG 세그먼트 오류: ${filename}`);
    if ([0xc0, 0xc1, 0xc2, 0xc3, 0xc5, 0xc6, 0xc7, 0xc9, 0xca, 0xcb, 0xcd, 0xce, 0xcf].includes(marker)) {
      // 세그먼트 길이 2바이트, 정밀도 1바이트 다음에 높이·너비가 온다.
      return [data.readUInt16BE(offset + 5), data.readUInt16BE(offset + 3)];
    }
    offset += size;
  }
  fail(`JPEG 크기 정보를 찾지 못했습니다: ${filename}`);
}

/** Task마다 0부터 시작하는 frame 번호를 별도 mapping과 정확히 연결한다. */
function loadCvat() {
  const exportData = JSON.parse(fs.readFileSync(path.join(CVAT_DIR, 'loco_remaining_1194_reviewed_raw.json'), 'utf8'));
  const tasks = exportData.tasks;
  if (tasks.length !== 3 || tasks.some((task) => !TASK_BATCH.has(Number(task.task_id)))) {
    fail('예상한 CVAT Task 11~13이 아닙니다');
  }
  const reviewed = new Map();
  for (const task of tasks) {
    const taskId = Number(task.task_id);
    const batch = TASK_BATCH.get(taskId);
    const mappingRows = readCsv(path.join(CVAT_DIR, `loco_person_cart_batch${String(batch).padStart(2, '0')}_mapping.csv`));
    const byFrame = new Map(mappingRows.map((row) => [row.cvat_frame_name, row]));
    if (byFrame.size !== mappingRows.length || mappingRows.length !== task.frames.length) {
      fail(`Task ${taskId}의 frame/mapping 개수 불일치`);
    }
    if (task.jobs.some((job) => job.state !== 'completed')) fail(`Task ${taskId}에 미완료 Job이 있습니다`);
    const labels = new Map(task.labels.map((label) => [Number(label.id), label.name]));
    if (labels.size !== CLASSES.length || CLASSES.some((name) => ![...labels.values()].includes(name))) {
      fail(`Task ${taskId} 클래스가 확정 5-class와 다릅니다`);
    }
    const shapesByFrame = new Map();
    for (const shape of task.shapes) {
      if (shape.outside) continue;
      if (shape.type !== 'rectangle') fail(`Task ${taskId}에 rectangle 이외 shape가 있습니다`);
      const frameIndex = Number(shape.frame);
      if (!Number.isInteger(frameIndex) || frameIndex < 0 || frameIndex >= task.frames.length) {
        fail(`Task ${taskId} frame 번호 오류`);
      }
      if (!shapesByFrame.has(frameIndex)) shapesByFrame.set(frameIndex, []);
      shapesByFrame.get(frameIndex).push(shape);
    }
    task.frames.forEach((frame, frameIndex) => {
      const mapping = byFrame.get(frame.name);
      if (!mapping) fail(`Task ${taskId} mapping 누락: ${frame.name}`);
      if (!fs.existsSync(mapping.source_image_path)) fail(`원본 이미지 누락: ${mapping.source_image_path}`);
      const width = Number(frame.width), height = Number(frame.height);
      const [actualWidth, actualHeight] = jpegDimensions(mapping.source_image_path);
      if (width !== actualWidth || height !== actualHeight) fail(`CVAT와 JPEG 크기 불일치: ${frame.name}`);
      const lines = [];
      for (const shape of shapesByFrame.get(frameIndex) || []) {
        if (!Array.isArray(shape.points) || shape.points.length !== 4) fail(`Task ${taskId} rectangle 좌표 오류`);
        const [x1, y1, x2, y2] = shape.points.map(Number);
        if (!(0 <= x1 && x1 < x2 && x2 <= width && 0 <= y1 && y1 < y2 && y2 <= height)) {
          fail(`Task ${taskId} 이미지 밖 bbox: ${frame.name}`);
        }
        const className = labels.get(Number(shape.label_id));
        const cls = CLASSES.indexOf(className);
        if (cls < 0) fail(`Task ${taskId} 알 수 없는 label_id`);
        lines.push(`${cls} ${((x1 + x2) / 2 / width).toFixed(8)} ${((y1 + y2) / 2 / height).toFixed(8)} ` +
          `${((x2 - x1) / width).toFixed(8)} ${((y2 - y1) / height).toFixed(8)}`);
      }
      const key = sourceKey(mapping.source_image_path);
      if (reviewed.has(key)) fail(`CVAT 원본 이미지 중복: ${mapping.source_image_path}`);
      validateYolo(lines, mapping.source_image_path);
      reviewed.set(key, {mapping, lines});
    });
  }
  if (reviewed.size !== 1194) fail(`CVAT 검수 이미지 수 오류: ${reviewed.size}`);
  return reviewed;
}

function keyed(rows, title) {
  const result = new Map();
  for (const row of rows) {
    const key = sourceKey(row.source_image_path);
    if (result.has(key)) fail(`${title}에 원본 이미지 경로 중복: ${key}`);
    result.set(key, row);
  }
  return result;
}

function main() {
  if ([OUTPUT, REPORT, STATS].some(fs.existsSync)) fail('기존 통합 풀/보고서를 덮어쓰지 않습니다');
  const oldRows = readCsv(EXISTING), newRows = readCsv(REMAINING), rawRows = readCsv(RAW_POOL);
  if (oldRows.length !== 4399 || newRows.length !== 1194 || rawRows.length !== 5593) {
    fail(`입력 수 불일치: 기존 ${oldRows.length}, 신규 ${newRows.length}, 원본 ${rawRows.length}`);
  }
  const old = keyed(oldRows, '기존 정제본'), recent = keyed(newRows, '최근 검수본'), raw = keyed(rawRows, '원본 목록');
  if (raw.size !== 5593) fail('원본 LOCO 경로가 5,593개가 아닙니다');
  if ([...old.keys()].some((key) => recent.has(key))) fail('기존/신규 이미지가 중복됩니다');
  if (old.size + recent.size !== raw.size || [...old.keys(), ...recent.keys()].some((key) => !raw.has(key))) {
    fail('통합 이미지 경로 집합이 LOCO 원본 5,593장과 다릅니다');
  }
  const reviewed = loadCvat();
  if (reviewed.size !== recent.size || [...reviewed.keys()].some((key) => !recent.has(key))) {
    fail('CVAT 최종 결과와 신규 이미지 목록이 다릅니다');
  }

  // 출력 생성 전 전체 라벨과 경로를 검사해 불완전한 정제본을 최대한 방지한다.
  const prepared = [];
  for (const [key, row] of old) {
    if (!fs.existsSync(row.source_image_path) || !fs.existsSync(row.output_label_path)) {
      fail(`기존 이미지/라벨 누락: ${key}`);
    }
    const lines = fs.readFileSync(row.output_label_path, 'utf8').split(/\r?\n/).filter(Boolean);
    validateYolo(lines, row.output_label_path);
    prepared.push({key, source: row.source_image_path, lines, group: row.group,
      previousSplit: row.split, labelSource: row.label_source});
  }
  for (const [key, row] of recent) {
    const item = reviewed.get(key);
    if (row.group !== item.mapping.group || row.split !== item.mapping.split) {
      fail(`CVAT mapping과 그룹/출처 split 불일치: ${key}`);
    }
    prepared.push({key, source: row.source_image_path, lines: item.lines,
      group: row.group, previousSplit: row.split, labelSource: 'cvat_remaining_1194'});
  }
  prepared.sort((a, b) => a.key.localeCompare(b.key, 'en'));

  fs.mkdirSync(path.join(OUTPUT, 'images'), {recursive: true});
  fs.mkdirSync(path.join(OUTPUT, 'labels'), {recursive: true});
  const manifest = [], provenance = new Map(), boxes = new Map(), images = new Map();
  let hardlinks = 0, copies = 0;
  prepared.forEach((item, index) => {
    const id = String(index + 1).padStart(6, '0');
    const outputImage = path.join(OUTPUT, 'images', `${id}${path.extname(item.source).toLowerCase()}`);
    const outputLabel = path.join(OUTPUT, 'labels', `${id}.txt`);
    try { fs.linkSync(item.source, outputImage); hardlinks++; }
    catch (error) {
      if (error.code !== 'EXDEV' && error.code !== 'EPERM' && error.code !== 'EACCES') throw error;
      fs.copyFileSync(item.source, outputImage); copies++;
    }
    fs.writeFileSync(outputLabel, item.lines.length ? item.lines.join('\n') + '\n' : '', 'utf8');
    const counts = validateYolo(item.lines, outputLabel);
    provenance.set(item.labelSource, (provenance.get(item.labelSource) || 0) + 1);
    counts.forEach((count, cls) => {
      const key = `${item.labelSource}|${CLASSES[cls]}`;
      boxes.set(key, (boxes.get(key) || 0) + count);
      if (count) images.set(key, (images.get(key) || 0) + 1);
    });
    manifest.push({image_id: id, source_image_path: path.resolve(item.source), output_image_path: outputImage,
      output_label_path: outputLabel, source_group: item.group, previous_split: item.previousSplit,
      label_source: item.labelSource, human_reviewed: String(HUMAN_SOURCES.has(item.labelSource)),
      annotation_count: item.lines.length});
  });
  writeCsv(path.join(OUTPUT, 'manifest.csv'), Object.keys(manifest[0]), manifest);
  const stats = [];
  for (const [source, count] of [...provenance].sort(([a], [b]) => a.localeCompare(b))) {
    for (const className of CLASSES) {
      const key = `${source}|${className}`;
      stats.push({label_source: source, class: className, images_in_source: count,
        images_with_class: images.get(key) || 0, annotations: boxes.get(key) || 0});
    }
  }
  writeCsv(STATS, Object.keys(stats[0]), stats);
  const humanCount = [...provenance].filter(([source]) => HUMAN_SOURCES.has(source)).reduce((sum, [, count]) => sum + count, 0);
  const totalBoxes = [...boxes.values()].reduce((sum, count) => sum + count, 0);
  const sourceLines = [...provenance].sort(([a], [b]) => a.localeCompare(b)).map(([name, count]) => `- \`${name}\`: ${count.toLocaleString()}장`).join('\n');
  const classLines = CLASSES.map((className) => {
    const count = [...provenance.keys()].reduce((sum, source) => sum + (boxes.get(`${source}|${className}`) || 0), 0);
    return `- \`${className}\`: ${count.toLocaleString()}개`;
  }).join('\n');
  const empty = manifest.filter((row) => row.annotation_count === 0).length;
  fs.writeFileSync(REPORT,
    `# LOCO 5,593장 통합 라벨 풀 v1\n\n` +
    `## 범위\n\n` +
    `- 기존 정제본 4,399장 + 최근 CVAT 검수본 1,194장 = 5,593장\n` +
    `- LOCO 원본 5,593장과 경로 집합 일치, 중복 원본 경로 0장\n` +
    `- 수동 검수 ${humanCount.toLocaleString()}장 / 자동 채택 ${(prepared.length - humanCount).toLocaleString()}장\n` +
    `- annotation ${totalBoxes.toLocaleString()}개, 빈 라벨 이미지 ${empty.toLocaleString()}장\n` +
    `- 원본 이미지·기존 라벨·CVAT 내보내기 수정 없음\n` +
    `- 이미지 저장: hardlink ${hardlinks.toLocaleString()}장, copy ${copies.toLocaleString()}장\n\n` +
    `## 라벨 출처\n\n${sourceLines}\n\n## 클래스별 annotation\n\n${classLines}\n\n` +
    `## 사용 제한 및 다음 단계\n\n` +
    `- 기존 split은 출처 기록(\`previous_split\`)일 뿐, 새 학습 split이 아니다.\n` +
    `- 자동 채택 1,861장은 사람 전수 검수본과 구별해야 한다.\n` +
    `- 학습용 data.yaml은 생성하지 않았다. 촬영 그룹 재분할·누수 검사가 다음 단계다.\n` +
    `- 출력 이미지는 원본의 하드링크일 수 있으므로 직접 편집하지 않는다.\n\n` +
    `manifest: \`${path.join(OUTPUT, 'manifest.csv')}\`  \n통계: \`${STATS}\`\n`, 'utf8');
  process.stdout.write(`images=${prepared.length} reviewed=${humanCount} auto=${prepared.length - humanCount} ` +
    `annotations=${totalBoxes} hardlinks=${hardlinks} copies=${copies}\n`);
}

try { main(); }
catch (error) { process.stderr.write(`${error.stack || error}\n`); process.exitCode = 1; }
