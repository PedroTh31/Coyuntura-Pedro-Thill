/**
 * radAR — lista de suscriptores del mail diario (ronda post-Twitter, Bloque 4, opción Google Form de Pedro).
 *
 * Va pegado en la hoja de cálculo que reciben los dos formularios de Google ("Suscribite" y "Darte de baja"):
 * Extensiones → Apps Script. Lo publica Pedro UNA vez como aplicación web (paso a paso en docs_internos/NEWSLETTER.md).
 *
 * El mail diario (enviar_mail.py) lo consulta con ?token=... y recibe {"emails": [...], "altas": {mail: fecha ISO}}:
 * las direcciones cuya última respuesta es un alta, con la fecha de esa alta (una baja por mail anterior a la fecha no
 * cuenta). Sin el token correcto no devuelve nada. Las direcciones nunca salen de acá a ningún otro lado.
 *
 * Infra de lanzamiento (12/12/2026): la baja va por mail con asunto BAJA (la lee enviar_mail.bajas); la pestaña
 * 'Bajas' es opcional (para dar de baja a alguien a mano). Si no hay pestaña 'Altas', se usa la primera de la hoja
 * (la de respuestas del formulario, sin renombrar).
 */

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
  var altas = {};
  emails.forEach(function (m) { if (ultimo[m].fecha) altas[m] = ultimo[m].fecha; });
  return salida_({ emails: emails, altas: altas, n: emails.length });
}

function leer_(nombre, alta, ultimo) {
  var libro = SpreadsheetApp.getActiveSpreadsheet();
  var hoja = libro.getSheetByName(nombre) || (alta ? libro.getSheets()[0] : null);
  if (!hoja || hoja.getLastRow() < 2) return;
  var datos = hoja.getDataRange().getValues();
  var cab = datos[0].map(function (c) { return String(c).toLowerCase(); });
  var colMail = cab.findIndex(function (c) { return c.indexOf('mail') >= 0 || c.indexOf('correo') >= 0; });
  var colFecha = cab.findIndex(function (c) { return c.indexOf('marca') >= 0 || c.indexOf('timestamp') >= 0; });
  if (colMail < 0) return;
  for (var i = 1; i < datos.length; i++) {
    var mail = String(datos[i][colMail] || '').trim().toLowerCase();
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(mail)) continue;
    var f = colFecha >= 0 ? new Date(datos[i][colFecha]) : null;
    var t = f && !isNaN(f.getTime()) ? f.getTime() : i;
    if (!ultimo[mail] || t >= ultimo[mail].t) {
      ultimo[mail] = { t: t, alta: alta, fecha: f && !isNaN(f.getTime()) ? f.toISOString() : null };
    }
  }
}

function salida_(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
