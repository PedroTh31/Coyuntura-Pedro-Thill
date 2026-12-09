/**
 * Radar AR — lista de suscriptores del mail diario (ronda post-Twitter, Bloque 4, opción Google Form de Pedro).
 *
 * Va pegado en la hoja de cálculo que reciben los dos formularios de Google ("Suscribite" y "Darte de baja"):
 * Extensiones → Apps Script. Lo publica Pedro UNA vez como aplicación web (paso a paso en docs_internos/NEWSLETTER.md).
 *
 * El mail diario (enviar_mail.py) lo consulta con ?token=... y recibe {"emails": [...]}: las direcciones cuya última
 * respuesta es un alta. Sin el token correcto no devuelve nada. Las direcciones nunca salen de acá a ningún otro lado.
 */

// Nombres de las pestañas de respuestas (renombrarlas así en la hoja).
var HOJA_ALTAS = 'Altas';
var HOJA_BAJAS = 'Bajas';

function doGet(e) {
  var token = PropertiesService.getScriptProperties().getProperty('TOKEN');
  if (!token || !e || !e.parameter || e.parameter.token !== token) {
    return salida_({ error: 'token' });
  }
  var ultimo = {};   // mail -> {t: fecha, alta: bool}
  leer_(HOJA_ALTAS, true, ultimo);
  leer_(HOJA_BAJAS, false, ultimo);
  var emails = Object.keys(ultimo).filter(function (m) { return ultimo[m].alta; }).sort();
  return salida_({ emails: emails, n: emails.length });
}

function leer_(nombre, alta, ultimo) {
  var hoja = SpreadsheetApp.getActiveSpreadsheet().getSheetByName(nombre);
  if (!hoja || hoja.getLastRow() < 2) return;
  var datos = hoja.getDataRange().getValues();
  var cab = datos[0].map(function (c) { return String(c).toLowerCase(); });
  var colMail = cab.findIndex(function (c) { return c.indexOf('mail') >= 0 || c.indexOf('correo') >= 0; });
  var colFecha = cab.findIndex(function (c) { return c.indexOf('marca') >= 0 || c.indexOf('timestamp') >= 0; });
  if (colMail < 0) return;
  for (var i = 1; i < datos.length; i++) {
    var mail = String(datos[i][colMail] || '').trim().toLowerCase();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(mail)) continue;
    var t = colFecha >= 0 ? new Date(datos[i][colFecha]).getTime() : i;
    if (!ultimo[mail] || t >= ultimo[mail].t) ultimo[mail] = { t: t, alta: alta };
  }
}

function salida_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
