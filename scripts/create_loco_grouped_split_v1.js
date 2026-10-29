/**
 * LOCO 5,593장 통합 풀을 촬영 세션 단위로 재분할하고 누수를 검사한다.
 * 인수 v1은 최초 기록, v2는 Validation 확장, v3는 Test 균형 재분할이다.
 *
 * source_group은 카메라까지 포함한다. 같은 날·같은 세션의 여러 카메라를
 * 서로 다른 split에 넣으면 같은 작업 장면이 학습과 평가에 함께 등장할 수
 * 있으므로 앞의 두 경로 성분(`subset/date_session`)을 분할 단위로 쓴다.
 * Validation/Test에는 사람이 검수한 라벨만 넣는다. 그 세션의 미검수 이미지는
 * Train으로 돌리지 않고 holdout_unreviewed로 분리해 세션 누수를 막는다.
 * 이 보류 이미지는 삭제된 것이 아니라 다음 검수 때 다시 사용할 수 있다.
 * 원본·통합 풀 이미지는 읽기만 하고 split 목록과 보고서만 새로 만든다.
 */

const fs = require('node:fs');
const path = require('node:path');
const crypto = require('node:crypto');

const ROOT = path.resolve(__dirname, '..');
const at = (relative) => path.join(ROOT, relative);
const VERSION = process.argv[2] || 'v1';
if (!['v1', 'v2', 'v3'].includes(VERSION)) throw new Error('사용법: node create_loco_grouped_split_v1.js [v1|v2|v3]');
const POOL = at('data/processed/final_five_class/loco_all_5593_pool_v1');
const OUTPUT = at(`data/processed/final_five_class/loco_grouped_split_${VERSION}`);
const REPORT = at(`reports/loco_grouped_split_${VERSION}.md`);
const STATS = at(`reports/loco_grouped_split_${VERSION}_class_statistics.csv`);
const GROUPS = at(`reports/loco_grouped_split_${VERSION}_groups.csv`);
const CLASSES = ['AMR', 'cart', 'forklift', 'palletjack', 'person'];

// 이미지/annotation 수와 사람 검수 비율을 확인한 뒤 평가에 필요한 네 클래스를
// 모두 포함하도록 고정했다. 모델 성능을 보고 고른 split이 아니다.
const VALIDATION_SESSIONS = new Set(VERSION === 'v1'
  ? ['subset-3/2019-12-17_10']
  : VERSION === 'v2' ? [
      'subset-2/2019-11-25_1',
      'subset-3/2019-12-17_9',
      'subset-4/2020-01-16_15',
      'subset-5/2020-03-05_2',
    ] : [
      'subset-2/2019-11-25_1',
      'subset-4/2020-01-16_15',
      'subset-5/2020-03-05_1',
    ]);
const TEST_SESSIONS = new Set(VERSION === 'v3' ? [
  'subset-2/2019-11-25_3',
  'subset-3/2019-12-17_9',
  'subset-4/2020-01-16_16',
  'subset-5/2020-03-05_2',
] : [
    'subset-5/2020-03-05_1',
    'subset-4/2020-01-16_16',
    'subset-2/2019-11-25_3',
  ]);
const SPLITS = ['train', 'valid', 'test', 'holdout_unreviewed'];

function fail(message) { throw new Error(message); }
function pathKey(filename) { return path.resolve(filename).toLowerCase(); }
function posix(filename) { return path.resolve(filename).replaceAll('\\', '/'); }
function csvValue(value) {
  const text = String(value);
  return /[",\r\n]/.test(text) ? `"${text.replaceAll('"', '""')}"` : text;
}
function writeCsv(filename, columns, rows) {
  const lines = [columns.join(','), ...rows.map((row) => columns.map((name) => csvValue(row[name])).join(','))];
  fs.writeFileSync(filename, '\uFEFF' + lines.join('\n') + '\n', 'utf8');
}

/** 원본 경로에는 쉼표가 실제로 포함되어 있으므로 따옴표를 해석한다. */
function readCsv(filename) {
  const input = fs.readFileSync(filename, 'utf8').replace(/^\uFEFF/, '');
  const rows = [];
  let row = [], field = '', quoted = false;
  for (let i = 0; i < input.length; i++) {
    const char = input[i];
    if (quoted) {
      if (char === '"' && input[i + 1] === '"') { field += '"'; i++; }
      else if (char === '"') quoted = false;
      else field += char;
    } else if (char === '"') quoted = true;
    else if (char === ',') { row.push(field); field = ''; }
    else if (char === '\r' || char === '\n') {
      if (char === '\r' && input[i + 1] === '\n') i++;
      row.push(field); field = '';
      if (row.some((value) => value !== '')) rows.push(row);
      row = [];
    } else field += char;
  }
  if (quoted) fail(`CSV 따옴표 오류: ${filename}`);
  if (row.length || field) { row.push(field); rows.push(row); }
  const [columns, ...values] = rows;
  if (!columns) fail(`빈 CSV: ${filename}`);
  return values.map((cells, index) => {
    if (cells.length !== columns.length) fail(`CSV 열 수 오류: ${filename}:${index + 2}`);
    return Object.fromEntries(columns.map((name, position) => [name, cells[position]]));
  });
}

/** 카메라 경로를 제거해 동일 세션의 다중 카메라를 한 단위로 묶는다. */
function sessionKey(sourceGroup) {
  const parts = sourceGroup.split('/');
  if (parts.length === 1 && parts[0] === 'subset-1') return parts[0];
  if (parts.length < 3 || !/^subset-[2-5]$/.test(parts[0]) || !parts[1]) {
    fail(`알 수 없는 LOCO 촬영 그룹 구조: ${sourceGroup}`);
  }
  return `${parts[0]}/${parts[1]}`;
}
function assign(row, session) {
  const reviewed = row.human_reviewed === 'true';
  if (VALIDATION_SESSIONS.has(session)) return reviewed ? 'valid' : 'holdout_unreviewed';
  if (TEST_SESSIONS.has(session)) return reviewed ? 'test' : 'holdout_unreviewed';
  return 'train';
}
function labelCounts(filename) {
  const counts = Array(CLASSES.length).fill(0);
  for (const [index, line] of fs.readFileSync(filename, 'utf8').split(/\r?\n/).filter(Boolean).entries()) {
    const fields = line.trim().split(/\s+/);
    const cls = Number(fields[0]);
    if (fields.length !== 5 || !Number.isInteger(cls) || cls < 0 || cls >= CLASSES.length) {
      fail(`라벨 형식/클래스 오류: ${filename}:${index + 1}`);
    }
    counts[cls]++;
  }
  return counts;
}
function hashFile(filename) {
  return crypto.createHash('sha256').update(fs.readFileSync(filename)).digest('hex');
}

function main() {
  if ([OUTPUT, REPORT, STATS, GROUPS].some(fs.existsSync)) fail('기존 split/보고서를 덮어쓰지 않습니다');
  if ([...VALIDATION_SESSIONS].some((key) => TEST_SESSIONS.has(key))) fail('Validation/Test 세션 중복');
  const rows = readCsv(path.join(POOL, 'manifest.csv'));
  if (rows.length !== 5593) fail(`LOCO 통합 풀이 5,593장이 아닙니다: ${rows.length}`);
  const imageKeys = new Set(), sourceKeys = new Set(), labelKeys = new Set();
  const splitRows = Object.fromEntries(SPLITS.map((split) => [split, []]));
  const sessions = new Map(), hashes = new Map();
  let exactDuplicates = 0, crossSplitDuplicates = 0;
  for (const row of rows) {
    const session = sessionKey(row.source_group);
    const split = assign(row, session);
    if (!fs.existsSync(row.output_image_path) || !fs.existsSync(row.output_label_path)) {
      fail(`이미지/라벨 누락: ${row.image_id}`);
    }
    const imageKey = pathKey(row.output_image_path);
    const source = pathKey(row.source_image_path);
    const labelKey = pathKey(row.output_label_path);
    if (imageKeys.has(imageKey) || sourceKeys.has(source) || labelKeys.has(labelKey)) {
      fail(`경로 중복: ${row.image_id}`);
    }
    imageKeys.add(imageKey); sourceKeys.add(source); labelKeys.add(labelKey);
    if (split !== 'train' && split !== 'holdout_unreviewed' && row.human_reviewed !== 'true') {
      fail(`미검수 라벨이 평가셋에 들어갔습니다: ${row.image_id}`);
    }
    const boxes = labelCounts(row.output_label_path);
    if (boxes.reduce((sum, count) => sum + count, 0) !== Number(row.annotation_count)) {
      fail(`manifest의 annotation 수 불일치: ${row.image_id}`);
    }
    const digest = hashFile(row.output_image_path);
    if (hashes.has(digest)) {
      exactDuplicates++;
      if (hashes.get(digest).split !== split) crossSplitDuplicates++;
    } else hashes.set(digest, {split, image_id: row.image_id});
    const item = {...row, session_group: session, split, counts: boxes};
    splitRows[split].push(item);
    if (!sessions.has(session)) sessions.set(session, {splits: new Set(), images: 0, reviewed: 0});
    const group = sessions.get(session);
    group.splits.add(split);
    group.images++;
    if (row.human_reviewed === 'true') group.reviewed++;
  }
  // 보류분과 Validation은 같은 세션일 수 있다. 학습과 평가, 또는 Validation과
  // Test 사이에 세션이 공유되면 명백한 누수이므로 중단한다.
  const evaluated = ['train', 'valid', 'test'];
  const sessionSets = Object.fromEntries(evaluated.map((split) => [split,
    new Set(splitRows[split].map((row) => row.session_group))]));
  for (let left = 0; left < evaluated.length; left++) {
    for (let right = left + 1; right < evaluated.length; right++) {
      const a = evaluated[left], b = evaluated[right];
      if ([...sessionSets[a]].some((key) => sessionSets[b].has(key))) fail(`${a}/${b} 촬영 세션 누수`);
    }
  }
  if (crossSplitDuplicates) fail(`split 사이 동일 SHA-256 이미지 ${crossSplitDuplicates}건`);
  if (sessionSets.valid.size !== VALIDATION_SESSIONS.size || sessionSets.test.size !== TEST_SESSIONS.size) {
    fail('예정한 Validation/Test 세션 중 하나가 비었습니다');
  }
  const expected = VERSION === 'v1'
    ? {train: 4414, valid: 449, test: 411, holdout_unreviewed: 319}
    : VERSION === 'v2'
      ? {train: 4407, valid: 476, test: 411, holdout_unreviewed: 299}
      : {train: 4407, valid: 458, test: 429, holdout_unreviewed: 299};
  for (const split of SPLITS) {
    if (splitRows[split].length !== expected[split]) fail(`${split} 이미지 수가 달라졌습니다`);
  }

  fs.mkdirSync(OUTPUT, {recursive: true});
  const allRows = [];
  for (const split of SPLITS) {
    const items = splitRows[split].sort((a, b) => a.image_id.localeCompare(b.image_id));
    fs.writeFileSync(path.join(OUTPUT, `${split}.txt`),
      items.map((row) => posix(row.output_image_path)).join('\n') + '\n', 'utf8');
    for (const item of items) {
      const {counts, ...plain} = item;
      allRows.push(plain);
    }
  }
  writeCsv(path.join(OUTPUT, 'manifest.csv'), Object.keys(allRows[0]), allRows);
  const stats = [];
  for (const split of SPLITS) {
    const items = splitRows[split];
    for (let cls = 0; cls < CLASSES.length; cls++) {
      stats.push({split, class: CLASSES[cls], images_in_split: items.length,
        images_with_class: items.filter((row) => row.counts[cls] > 0).length,
        annotations: items.reduce((sum, row) => sum + row.counts[cls], 0)});
    }
  }
  writeCsv(STATS, Object.keys(stats[0]), stats);
  const groupRows = [...sessions].sort(([a], [b]) => a.localeCompare(b)).map(([session, item]) => ({
    session_group: session, images: item.images, human_reviewed: item.reviewed,
    automatic: item.images - item.reviewed, assigned_splits: [...item.splits].sort().join('|'),
  }));
  writeCsv(GROUPS, Object.keys(groupRows[0]), groupRows);
  fs.writeFileSync(path.join(OUTPUT, 'data.yaml'),
    `path: ${posix(POOL)}\n` +
    `train: ${posix(path.join(OUTPUT, 'train.txt'))}\n` +
    `val: ${posix(path.join(OUTPUT, 'valid.txt'))}\n` +
    `test: ${posix(path.join(OUTPUT, 'test.txt'))}\n` +
    `nc: 5\nnames:\n` + CLASSES.map((name, index) => `  ${index}: ${name}`).join('\n') + '\n', 'utf8');
  const splitTable = SPLITS.map((split) => {
    const items = splitRows[split];
    const reviewed = items.filter((row) => row.human_reviewed === 'true').length;
    return `| ${split} | ${items.length.toLocaleString()} | ${reviewed.toLocaleString()} | ${sessionSets[split]?.size ||
      new Set(items.map((row) => row.session_group)).size} |`;
  }).join('\n');
  const classTable = CLASSES.map((name) => `| ${name} | ` +
    ['train', 'valid', 'test'].map((split) => stats.find((row) => row.split === split && row.class === name).annotations).join(' | ') + ' |').join('\n');
  const evaluationSessions = ['valid', 'test'].flatMap((split) =>
    [...new Set(splitRows[split].map((row) => row.session_group))].sort().map((session) => {
      const count = splitRows[split].filter((row) => row.session_group === session).length;
      return `| ${split} | ${session} | ${count} | ${(100 * count / splitRows[split].length).toFixed(1)}% |`;
    })).join('\n');
  fs.writeFileSync(REPORT,
    `# LOCO 5,593장 촬영 세션 분할 ${VERSION}\n\n` +
    (VERSION === 'v1' ? `> 이전 분할 기록. 현재는 Validation을 여러 세션으로 넓힌 v2를 사용한다.\n\n` : '') +
    `## 기준\n\n` +
    `- 카메라별 37개 그룹 대신 같은 날짜·세션의 카메라를 묶은 ${sessions.size}개 촬영 세션을 기준으로 분할\n` +
    `- Validation: ${[...VALIDATION_SESSIONS].map((item) => `\`${item}\``).join(', ')}\n` +
    `- Test: ${[...TEST_SESSIONS].map((item) => `\`${item}\``).join(', ')}\n` +
    `- 평가에는 사람 검수본만 사용. 평가 세션의 미검수 이미지는 삭제하지 않고 보류\n` +
    `- 클래스 수와 검수 출처만 보고 세션을 고정했으며 모델 성능은 사용하지 않음\n\n` +
    `## 분할 결과\n\n| 구분 | 이미지 | 수동 검수 | 촬영 세션 |\n| --- | ---: | ---: | ---: |\n${splitTable}\n\n` +
    `## 평가 세션별 이미지\n\n| 구분 | 촬영 세션 | 이미지 | 비율 |\n| --- | --- | ---: | ---: |\n${evaluationSessions}\n\n` +
    (VERSION === 'v3' ? `- Test 최대 두 세션 비중은 v2 92.9%에서 v3 69.0%로 감소했다. 단, 가장 작은 세션은 29장(6.8%)이다.\n\n` : '') +
    `## 클래스별 bbox\n\n| 클래스 | Train | Validation | Test |\n| --- | ---: | ---: | ---: |\n${classTable}\n\n` +
    `LOCO에는 AMR 정답 박스가 없으므로 AMR 성능은 다른 데이터셋에서 평가해야 한다.\n\n` +
    `## 누수 검사\n\n` +
    `- 전체 5,593장에 대해 원본 경로·출력 이미지 경로·라벨 경로 중복 0건\n` +
    `- Train/Validation/Test 사이 촬영 세션 중복 0건\n` +
    `- 이미지 SHA-256 완전 중복 ${exactDuplicates}건, split 사이 완전 중복 ${crossSplitDuplicates}건\n` +
    `- 평가셋의 자동 채택 라벨 0장\n` +
    `- 가까운 다른 세션·같은 물류창고의 *시각적으로 비슷한* 장면까지 이 검사로 배제한 것은 아님\n` +
    (VERSION === 'v1'
      ? `- Validation은 한 세션 449장이며 cart 56개로 분포가 치우쳐 있어, 단독 조기 종료 지표로 쓰기보다 Addverb·AI-Hub Validation과 함께 판단해야 함\n`
      : VERSION === 'v2'
        ? `- Validation은 서로 다른 네 촬영 세션·네 subset에서 왔지만, 같은 subset의 다른 세션과 시각적으로 비슷할 가능성은 남음\n`
        : `- Validation은 세 세션·세 subset, Test는 네 세션·네 subset으로 구성했지만 같은 subset의 다른 세션과 시각적으로 비슷할 수 있음\n`) +
    (VERSION === 'v3'
      ? `- 이전 모델은 새 Test의 일부 이미지를 학습에 사용했으므로 과거 모델과 이 Test의 점수를 공정 비교할 수 없음. 이후 실험을 같은 분할에서 처음부터 재학습해 비교해야 함\n\n`
      : `- 이전 모델은 일부 새 Test 이미지를 checkpoint 선택용 Validation으로 보았으므로, 이 Test가 모든 과거 모델에 대해 완전히 신규인 것은 아님. 새 모델끼리는 같은 split·조건으로 비교해야 함\n\n`) +
    `## 산출물과 사용 제한\n\n` +
    `- 학습 설정: \`${path.join(OUTPUT, 'data.yaml')}\`\n` +
    `- 상세 split manifest: \`${path.join(OUTPUT, 'manifest.csv')}\`\n` +
    `- 세션 배정표: \`${GROUPS}\`\n` +
    `- 원본·통합 풀 이미지/라벨은 수정하지 않음. 학습은 아직 실행하지 않음.\n`, 'utf8');
  process.stdout.write(`train=${splitRows.train.length} valid=${splitRows.valid.length} test=${splitRows.test.length} ` +
    `holdout=${splitRows.holdout_unreviewed.length} sessions=${sessions.size} ` +
    `duplicate_hashes=${exactDuplicates} cross_split_hashes=${crossSplitDuplicates}\n`);
}

try { main(); }
catch (error) { process.stderr.write(`${error.stack || error}\n`); process.exitCode = 1; }
