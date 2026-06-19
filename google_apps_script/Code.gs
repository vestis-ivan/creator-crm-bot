const SPREADSHEET_ID = '1IsPkRFeXl1mrRk7hycevFkohZRnXwDOp4wtectlqgoA';
const SECRET = 'rGaisyQlBCYtjMgUJeROu1802ofkSTDqc7x4ANvzKImZ6HEh';
const BOT_PREFIX = 'BOT_';

function doPost(e) {
  try {
    const request = JSON.parse(e.postData.contents || '{}');
    if (request.secret !== SECRET) {
      return jsonResponse({ ok: false, error: 'unauthorized' }, 403);
    }

    const op = request.op;
    const payload = request.payload || {};
    const ss = SpreadsheetApp.openById(SPREADSHEET_ID);

    if (op === 'worksheets') {
      return ok({ sheets: ss.getSheets().map(sheet => sheet.getName()) });
    }
    if (op === 'sheet_exists') {
      return ok({ exists: Boolean(ss.getSheetByName(payload.sheet)) });
    }
    if (op === 'add_worksheet') {
      assertBotSheet(payload.sheet);
      let sheet = ss.getSheetByName(payload.sheet);
      if (!sheet) {
        sheet = ss.insertSheet(payload.sheet);
      }
      const rows = Number(payload.rows || 1000);
      const cols = Number(payload.cols || 20);
      if (sheet.getMaxRows() < rows) sheet.insertRowsAfter(sheet.getMaxRows(), rows - sheet.getMaxRows());
      if (sheet.getMaxColumns() < cols) sheet.insertColumnsAfter(sheet.getMaxColumns(), cols - sheet.getMaxColumns());
      return ok({ title: sheet.getName() });
    }
    if (op === 'hide_sheet') {
      assertBotSheet(payload.sheet);
      const sheet = ss.getSheetByName(payload.sheet);
      if (!sheet) return ok({ ok: false, error: 'worksheet_not_found' });
      sheet.hideSheet();
      return ok({ hidden: true });
    }
    if (op === 'show_sheet') {
      assertBotSheet(payload.sheet);
      const sheet = ss.getSheetByName(payload.sheet);
      if (!sheet) return ok({ ok: false, error: 'worksheet_not_found' });
      sheet.showSheet();
      return ok({ shown: true });
    }
    if (op === 'move_sheet') {
      assertBotSheet(payload.sheet);
      const sheet = ss.getSheetByName(payload.sheet);
      if (!sheet) return ok({ ok: false, error: 'worksheet_not_found' });
      ss.setActiveSheet(sheet);
      ss.moveActiveSheet(Number(payload.index || 1));
      return ok({ moved: true });
    }

    const sheet = ss.getSheetByName(payload.sheet);
    if (!sheet) {
      return ok({ ok: false, error: 'worksheet_not_found' });
    }

    if (op === 'row_values') {
      const row = Number(payload.row || 1);
      if (sheet.getLastColumn() < 1) return ok({ values: [] });
      return ok({ values: sheet.getRange(row, 1, 1, sheet.getLastColumn()).getDisplayValues()[0] });
    }
    if (op === 'col_values') {
      const col = Number(payload.col || 1);
      if (sheet.getLastRow() < 1) return ok({ values: [] });
      return ok({ values: sheet.getRange(1, col, sheet.getLastRow(), 1).getDisplayValues().map(row => row[0]) });
    }
    if (op === 'get_all_values') {
      const lastRow = sheet.getLastRow();
      const lastCol = sheet.getLastColumn();
      if (lastRow < 1 || lastCol < 1) return ok({ values: [] });
      return ok({ values: sheet.getRange(1, 1, lastRow, lastCol).getDisplayValues() });
    }
    if (op === 'get_all_records') {
      const lastRow = sheet.getLastRow();
      const lastCol = sheet.getLastColumn();
      if (lastRow < 2 || lastCol < 1) return ok({ records: [] });
      const values = sheet.getRange(1, 1, lastRow, lastCol).getDisplayValues();
      const headers = values[0].map(value => String(value || '').trim());
      const records = values.slice(1).map(row => {
        const record = {};
        headers.forEach((header, index) => {
          if (header) record[header] = row[index] || '';
        });
        return record;
      });
      return ok({ records });
    }

    assertBotSheet(payload.sheet);

    if (op === 'append_row') {
      sheet.appendRow(payload.row || []);
      return ok({ appended: 1 });
    }
    if (op === 'append_rows') {
      const rows = payload.rows || [];
      if (rows.length) {
        sheet.getRange(sheet.getLastRow() + 1, 1, rows.length, rows[0].length).setValues(rows);
      }
      return ok({ appended: rows.length });
    }
    if (op === 'update') {
      const values = payload.values || [[]];
      const rangeText = String(payload.range || 'A1');
      const range = rangeText.includes(':')
        ? sheet.getRange(rangeText)
        : sheet.getRange(rangeText).offset(0, 0, values.length, values[0].length);
      range.setValues(values);
      return ok({ updated: true });
    }
    if (op === 'clear') {
      sheet.clearContents();
      return ok({ cleared: true });
    }

    return ok({ ok: false, error: 'unknown_op' });
  } catch (err) {
    return ok({ ok: false, error: String(err && err.message ? err.message : err) });
  }
}

function assertBotSheet(sheetName) {
  if (!String(sheetName || '').startsWith(BOT_PREFIX)) {
    throw new Error('write_denied_for_non_bot_sheet');
  }
}

function ok(data) {
  data.ok = data.ok !== false;
  return jsonResponse(data, 200);
}

function jsonResponse(data, statusCode) {
  return ContentService
    .createTextOutput(JSON.stringify(data))
    .setMimeType(ContentService.MimeType.JSON);
}
