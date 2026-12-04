import { forwardRef, useMemo } from 'react';

// PRISMA 2020 flow diagram (new reviews: databases + other methods), drawn as
// SVG from the counts the server computes from the project's library.
// It is an exported figure, so it uses literal print colours and a font
// stack that exists on any machine, not the app's tokens and web fonts.
const C = { ink: '#161616', ink2: '#474b52', rule: '#9a9d98', band: '#ececE6', phase: '#d8eef9', paper: '#ffffff' };
const FONT = 'Arial, Helvetica, sans-serif';
const FS = 12.5;            // body text size
const LH = 16;              // line height
const PAD = 10;
const BOX_W = 270;
const GAP_X = 40;           // between a main box and its side box
const GAP_Y = 30;           // between rows
const PHASE_W = 26;
const COL_GAP = 50;         // between the databases and other-methods columns

function wrap(text, width) {
  const max = Math.floor((width - 2 * PAD) / (FS * 0.53));
  const words = String(text).split(' ');
  const lines = [];
  let cur = '';
  for (const w of words) {
    if ((cur + ' ' + w).trim().length > max && cur) {
      lines.push(cur);
      cur = w;
    } else cur = (cur + ' ' + w).trim();
  }
  if (cur) lines.push(cur);
  return lines;
}

function wrapChars(text, max) {
  const lines = [];
  let cur = '';
  for (const w of text.split(' ')) {
    if ((cur + ' ' + w).trim().length > max && cur) { lines.push(cur); cur = w; } else cur = (cur + ' ' + w).trim();
  }
  if (cur) lines.push(cur);
  return lines;
}

/** A box spec → {lines: [{text, bold, indent}], h} */
function box(title, n, items = []) {
  const lines = wrap(`${title} (n = ${n})`, BOX_W).map((text) => ({ text, bold: true }));
  for (const [label, count] of items) {
    wrap(`${label} (n = ${count})`, BOX_W - 14).forEach((text, i) => lines.push({ text, indent: i === 0 ? 8 : 18 }));
  }
  return { lines, h: lines.length * LH + 2 * PAD };
}

function Box({ x, y, b, h }) {
  return (
    <g>
      <rect x={x} y={y} width={BOX_W} height={h} fill={C.paper} stroke={C.ink} strokeWidth="1" />
      {b.lines.map((l, i) => (
        <text key={i} x={x + PAD + (l.indent || 0)} y={y + PAD + (i + 0.8) * LH} fontSize={FS}
              fontWeight={l.bold ? 700 : 400} fill={l.bold ? C.ink : C.ink2} fontFamily={FONT}>
          {l.indent ? `${l.indent === 8 ? '• ' : '  '}${l.text}` : l.text}
        </text>
      ))}
    </g>
  );
}

function Arrow({ x1, y1, x2, y2 }) {
  return <line x1={x1} y1={y1} x2={x2} y2={y2} stroke={C.ink} strokeWidth="1.2" markerEnd="url(#prisma-arrow)" />;
}

const entries = (o) => Object.entries(o || {});

const PrismaDiagram = forwardRef(function PrismaDiagram({ prisma, title }, ref) {
  const layout = useMemo(() => {
    const d = prisma.databases;
    const o = prisma.other;
    const left = PHASE_W + 14;
    const dbMain = left;
    const dbSide = dbMain + BOX_W + GAP_X;
    const oMain = dbSide + BOX_W + COL_GAP;
    const oSide = oMain + BOX_W + GAP_X;
    const width = (o ? oSide + BOX_W : dbSide + BOX_W) + 10;

    const rows = [
      {
        phase: 'Identification',
        dbMain: box('Records identified from databases', d.identified, entries(d.identified_by_source)),
        dbSide: box('Records removed before screening', d.duplicates + d.removed_total,
          [['Duplicate records', d.duplicates], ...entries(d.removed)]),
        oMain: o && box('Records identified from other methods', o.identified, entries(o.identified_by_origin)),
        oSide: o && box('Records removed', o.duplicates + o.removed_total,
          [['Already in the library', o.duplicates], ...entries(o.removed)].filter(([, n]) => n)),
      },
      {
        phase: 'Screening',
        dbMain: box('Records screened', d.screened),
        dbSide: box('Records excluded', d.excluded_screening_total, entries(d.excluded_screening)),
      },
      {
        dbMain: box('Reports sought for retrieval', d.sought),
        dbSide: box('Full text not available, assessed on abstract', d.abstract_only),
        oMain: o && box('Reports sought for retrieval', o.sought),
        oSide: o && box('Full text not available, assessed on abstract', o.abstract_only),
      },
      {
        dbMain: box('Reports assessed for eligibility', d.assessed),
        dbSide: box('Reports excluded', d.excluded_eligibility_total, entries(d.excluded_eligibility)),
        oMain: o && box('Reports assessed for eligibility', o.assessed),
        oSide: o && box('Reports excluded', o.excluded_total, entries(o.excluded)),
      },
      {
        phase: 'Included',
        dbMain: box('Studies included in review', prisma.included,
          o ? [['From databases', d.included], ['From other methods', o.included]] : []),
      },
    ];

    let y = 48;                         // below the column header bands
    const placed = rows.map((r) => {
      // A row alone in its phase band must be tall enough for the band's rotated label.
      const h = Math.max(r.phase === 'Included' ? 72 : 0,
        ...['dbMain', 'dbSide', 'oMain', 'oSide'].filter((k) => r[k]).map((k) => r[k].h));
      const out = { ...r, y, h };
      y += h + GAP_Y;
      return out;
    });
    const height = y + 34;
    // Phase bands: Identification = row 0, Screening = rows 1–3, Included = row 4
    const band = (a, b) => ({ y: placed[a].y, h: placed[b].y + placed[b].h - placed[a].y });
    const phases = [
      { label: 'Identification', ...band(0, 0) },
      { label: 'Screening', ...band(1, 3) },
      { label: 'Included', ...band(4, 4) },
    ];
    return { placed, phases, width, height, dbMain, dbSide, oMain, oSide, o };
  }, [prisma]);

  const { placed, phases, width, height, dbMain, dbSide, oMain, oSide, o } = layout;
  const a = prisma.automation || {};
  const note = `Screening was AI-assisted (${a.screening_model || 'language model'}, titles and abstracts)`
    + `${a.user_decisions ? `; ${a.user_decisions} decision${a.user_decisions === 1 ? '' : 's'} made or changed by the reviewer` : ''}.`
    + ` Generated by Ibid${title ? ` for “${title.slice(0, 70)}${title.length > 70 ? '…' : ''}”` : ''}, ${new Date().toLocaleDateString()}.`;
  const noteLines = wrapChars(note, Math.floor((width - dbMain - 10) / 5.6));

  return (
    <svg ref={ref} xmlns="http://www.w3.org/2000/svg" viewBox={`0 0 ${width} ${height}`} width={width} height={height}
         className="prisma-svg" role="img" aria-label="PRISMA 2020 flow diagram">
      <defs>
        <marker id="prisma-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
          <path d="M 0 0 L 10 5 L 0 10 z" fill={C.ink} />
        </marker>
      </defs>
      <rect x="0" y="0" width={width} height={height} fill={C.paper} />

      <rect x={dbMain} y="6" width={dbSide + BOX_W - dbMain} height="28" fill={C.band} />
      <text x={(dbMain + dbSide + BOX_W) / 2} y="25" textAnchor="middle" fontSize="13.5" fontWeight="700" fontFamily={FONT} fill={C.ink}>
        Identification of studies via databases
      </text>
      {o && (
        <>
          <rect x={oMain} y="6" width={oSide + BOX_W - oMain} height="28" fill={C.band} />
          <text x={(oMain + oSide + BOX_W) / 2} y="25" textAnchor="middle" fontSize="13.5" fontWeight="700" fontFamily={FONT} fill={C.ink}>
            Identification of studies via other methods
          </text>
        </>
      )}

      {phases.map((p) => (
        <g key={p.label}>
          <rect x="4" y={p.y} width={PHASE_W} height={p.h} fill={C.phase} />
          <text transform={`translate(${4 + PHASE_W / 2 + 5}, ${p.y + p.h / 2}) rotate(-90)`} textAnchor="middle"
                fontSize="13" fontWeight="700" fontFamily={FONT} fill={C.ink}>{p.label}</text>
        </g>
      ))}

      {placed.map((r, i) => {
        const mid = r.y + r.h / 2;
        const next = placed[i + 1];
        return (
          <g key={i}>
            <Box x={dbMain} y={r.y} b={r.dbMain} h={r.h} />
            {r.dbSide && <><Box x={dbSide} y={r.y} b={r.dbSide} h={r.h} /><Arrow x1={dbMain + BOX_W} y1={mid} x2={dbSide - 2} y2={mid} /></>}
            {next && <Arrow x1={dbMain + BOX_W / 2} y1={r.y + r.h} x2={dbMain + BOX_W / 2} y2={next.y - 2} />}
            {r.oMain && <Box x={oMain} y={r.y} b={r.oMain} h={r.h} />}
            {r.oSide && <><Box x={oSide} y={r.y} b={r.oSide} h={r.h} /><Arrow x1={oMain + BOX_W} y1={mid} x2={oSide - 2} y2={mid} /></>}
            {/* other methods skip screening: identification → sought, then down to assessed */}
            {o && i === 0 && <Arrow x1={oMain + BOX_W / 2} y1={r.y + r.h} x2={oMain + BOX_W / 2} y2={placed[2].y - 2} />}
            {o && i === 2 && <Arrow x1={oMain + BOX_W / 2} y1={r.y + r.h} x2={oMain + BOX_W / 2} y2={placed[3].y - 2} />}
            {o && i === 3 && (
              <path d={`M ${oMain + BOX_W / 2} ${r.y + r.h} V ${next.y + next.h / 2} H ${dbMain + BOX_W + 2}`}
                    fill="none" stroke={C.ink} strokeWidth="1.2" markerEnd="url(#prisma-arrow)" />
            )}
          </g>
        );
      })}

      {noteLines.map((line, i) => (
        <text key={i} x={dbMain} y={height - 30 + i * 14 - (noteLines.length - 2) * 14} fontSize="11" fontFamily={FONT} fill={C.ink2}>{line}</text>
      ))}
    </svg>
  );
});

export default PrismaDiagram;

/** Download the diagram as SVG or PNG (2×), with no extra libraries. */
export async function downloadPrisma(svg, format, name = 'prisma-flow') {
  const xml = new XMLSerializer().serializeToString(svg);
  const svgBlob = new Blob([`<?xml version="1.0" encoding="UTF-8"?>\n${xml}`], { type: 'image/svg+xml;charset=utf-8' });
  if (format === 'svg') return save(svgBlob, `${name}.svg`);
  const url = URL.createObjectURL(svgBlob);
  try {
    const img = new Image();
    await new Promise((res, rej) => { img.onload = res; img.onerror = rej; img.src = url; });
    const scale = 2;
    const canvas = document.createElement('canvas');
    canvas.width = svg.viewBox.baseVal.width * scale;
    canvas.height = svg.viewBox.baseVal.height * scale;
    const ctx = canvas.getContext('2d');
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    const png = await new Promise((res) => canvas.toBlob(res, 'image/png'));
    save(png, `${name}.png`);
  } finally {
    URL.revokeObjectURL(url);
  }
}

function save(blob, filename) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(blob);
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}
