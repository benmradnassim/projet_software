import { formatDate, tnd3 } from '../../lib/format';

const MIME_XLSX = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet';
const SHEET_NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main';
const OFFICE_REL = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships';
const PACKAGE_NS = 'http://schemas.openxmlformats.org/package/2006';

const escapeXml = (value) => String(value)
  .replace(/[\u0000-\u0008\u000B\u000C\u000E-\u001F\uFFFE\uFFFF]/g, '')
  .replaceAll('&', '&amp;')
  .replaceAll('<', '&lt;')
  .replaceAll('>', '&gt;');

function crc32(bytes) {
  let crc = 0xffffffff;

  for (const byte of bytes) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit += 1) {
      crc = (crc >>> 1) ^ (0xedb88320 & -(crc & 1));
    }
  }

  return (crc ^ 0xffffffff) >>> 0;
}

// Un classeur XLSX contient des fichiers XML dans une archive ZIP.
function workbookArchive(files) {
  const encoder = new TextEncoder();
  const entries = [];
  const directory = [];
  let offset = 0;
  let directorySize = 0;

  for (const [path, xml] of Object.entries(files)) {
    const name = encoder.encode(path);
    const data = encoder.encode(`<?xml version="1.0" encoding="UTF-8"?>${xml}`);
    const crc = crc32(data);

    const local = new DataView(new ArrayBuffer(30));
    local.setUint32(0, 0x04034b50, true);
    local.setUint16(4, 20, true);
    local.setUint16(12, 33, true);
    local.setUint32(14, crc, true);
    local.setUint32(18, data.length, true);
    local.setUint32(22, data.length, true);
    local.setUint16(26, name.length, true);
    entries.push(local.buffer, name, data);

    const central = new DataView(new ArrayBuffer(46));
    central.setUint32(0, 0x02014b50, true);
    central.setUint16(4, 20, true);
    central.setUint16(6, 20, true);
    central.setUint16(14, 33, true);
    central.setUint32(16, crc, true);
    central.setUint32(20, data.length, true);
    central.setUint32(24, data.length, true);
    central.setUint16(28, name.length, true);
    central.setUint32(42, offset, true);
    directory.push(central.buffer, name);

    directorySize += central.byteLength + name.length;
    offset += local.byteLength + name.length + data.length;
  }

  const end = new DataView(new ArrayBuffer(22));
  const count = Object.keys(files).length;
  end.setUint32(0, 0x06054b50, true);
  end.setUint16(8, count, true);
  end.setUint16(10, count, true);
  end.setUint32(12, directorySize, true);
  end.setUint32(16, offset, true);

  return new Blob([...entries, ...directory, end.buffer], { type: MIME_XLSX });
}

function relationship(type, target) {
  return `<Relationships xmlns="${PACKAGE_NS}/relationships">
    <Relationship Id="rId1" Type="${OFFICE_REL}/${type}" Target="${target}"/>
  </Relationships>`;
}

export function downloadCampaignWorkbook(headers, rows) {
  const sheetRows = [headers, ...rows].map((row) =>
    `<row>${row.map((value) => Number.isFinite(value)
      ? `<c><v>${value}</v></c>`
      : `<c t="inlineStr"><is><t xml:space="preserve">${escapeXml(value)}</t></is></c>`
    ).join('')}</row>`
  ).join('');

  const workbook = workbookArchive({
    '[Content_Types].xml': `<Types xmlns="${PACKAGE_NS}/content-types">
      <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
      <Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
      <Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
    </Types>`,
    '_rels/.rels': relationship('officeDocument', 'xl/workbook.xml'),
    'xl/workbook.xml': `<workbook xmlns="${SHEET_NS}" xmlns:r="${OFFICE_REL}">
      <sheets><sheet name="Mes campagnes" sheetId="1" r:id="rId1"/></sheets>
    </workbook>`,
    'xl/_rels/workbook.xml.rels': relationship('worksheet', 'worksheets/sheet1.xml'),
    'xl/worksheets/sheet1.xml': `<worksheet xmlns="${SHEET_NS}">
      <cols>
        <col min="1" max="1" width="48" customWidth="1"/>
        <col min="2" max="${headers.length}" width="20" customWidth="1"/>
      </cols>
      <sheetData>${sheetRows}</sheetData>
    </worksheet>`,
  });

  const url = URL.createObjectURL(workbook);
  const link = document.createElement('a');
  link.href = url;
  link.download = 'mes-campagnes.xlsx';
  document.body.append(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export async function printCampaignSheet(campaign, status, progress) {
  const popup = window.open('', '_blank');
  if (!popup) return false;

  popup.opener = null;

  const doc = popup.document;
  const title = campaign.titre || 'Campagne';
  doc.documentElement.lang = 'fr';
  doc.title = title;

  const tokens = getComputedStyle(document.documentElement);
  const style = doc.createElement('style');

  style.textContent = `
    @page { size: A4 portrait; margin: 14mm; }

    body {
      max-width: 182mm;
      margin: 0 auto;
      font: 14px/1.55 system-ui, sans-serif;
      color: ${tokens.getPropertyValue('--navy')};
      overflow-wrap: anywhere;
    }

    h1 {
      margin: 0 0 4mm;
      font-size: 28px;
      line-height: 1.2;
    }

    h2 {
      margin: 6mm 0 2mm;
      font-size: 17px;
      break-after: avoid;
    }

    img {
      display: block;
      max-width: 100%;
      max-height: 80mm;
      margin: 0 auto 5mm;
    }

    dl {
      display: grid;
      grid-template-columns: 1fr 1fr;
      gap: 3mm 5mm;
    }

    dl div {
      border-top: 1px solid;
      padding-top: 2mm;
      break-inside: avoid;
    }

    dt { font-weight: 700; }
    dd { margin: 0; }
    p { white-space: pre-wrap; }
  `;

  doc.head.append(style);

  const heading = doc.createElement('h1');
  heading.textContent = title;
  doc.body.append(heading);

  const imageUrl = campaign.image || campaign.photo;
  let imageReady;

  if (imageUrl) {
    const image = doc.createElement('img');
    image.alt = 'Photo de la campagne';
    image.src = new URL(imageUrl, document.baseURI).href;
    doc.body.append(image);

    imageReady = image.decode().catch(() => {
      const message = doc.createElement('p');
      message.textContent = 'Photo indisponible';
      image.replaceWith(message);
    });
  }

  const date = (value) => value ? formatDate(value) : '—';

  const fields = [
    ['Référence', campaign.id],
    ['Statut', status],
    ['Catégorie', campaign.categorie],
    ['Organisateur', campaign.organisateur_nom || campaign.organisation || campaign.organisateur],
    ['Ville', campaign.ville],
    ['Point de collecte', campaign.point_collecte],
    ['Date de début', date(campaign.date_debut)],
    ['Date de fin', date(campaign.date_fin)],
    ['Objectif', tnd3(campaign.objectif_montant)],
    ['Montant collecté', tnd3(campaign.montant_collecte)],
    ['Progression', `${progress} %`],
    ['Créée le', date(campaign.cree_le)],
    ['Modifiée le', date(campaign.modifie_le)],
  ];

  const details = doc.createElement('dl');

  for (const [label, value] of fields) {
    const field = doc.createElement('div');
    const term = doc.createElement('dt');
    const definition = doc.createElement('dd');

    term.textContent = label;
    definition.textContent = value ?? '—';
    if (definition.textContent === '') definition.textContent = '—';

    field.append(term, definition);
    details.append(field);
  }

  const descriptionHeading = doc.createElement('h2');
  descriptionHeading.textContent = 'Description';

  const description = doc.createElement('p');
  description.textContent = campaign.description || '—';
  doc.body.append(details, descriptionHeading, description);

  const besoinsHeading = doc.createElement('h2');
  besoinsHeading.textContent = 'Besoins matériels';
  doc.body.append(besoinsHeading);

  if (Array.isArray(campaign.besoins) && campaign.besoins.length) {
    const besoins = doc.createElement('ul');

    for (const besoin of campaign.besoins) {
      const item = doc.createElement('li');
      item.textContent = Array.isArray(besoin) ? besoin.join(' · ') : String(besoin);
      besoins.append(item);
    }

    doc.body.append(besoins);
  } else {
    const aucun = doc.createElement('p');
    aucun.textContent = 'Aucun besoin indiqué.';
    doc.body.append(aucun);
  }

  await imageReady;

  if (!popup.closed) {
    popup.focus();
    popup.print();
  }

  return true;
}