/* Acciones declaradas en el HTML con atributos data-*, en lugar de manejadores
 * en linea (onsubmit, onclick...), que la politica de seguridad de contenido
 * bloquea.
 *
 *   data-confirmar="¿...?"  en un formulario o en su boton de envio: pregunta
 *                           antes de enviar.
 *   data-autoenviar         en un campo: envia su formulario al cambiar.
 *   data-quitar="selector"  en un boton: retira su contenedor mas cercano.
 *   data-imprimir           en un boton: abre el dialogo de impresion.
 */
(function () {
  'use strict';

  // En fase de captura: si la persona cancela, ningun otro manejador del envio
  // (por ejemplo uno que mande el formulario por fetch) llega a ejecutarse.
  document.addEventListener('submit', function (evento) {
    var formulario = evento.target;
    var boton = evento.submitter;
    var pregunta = (boton && boton.getAttribute('data-confirmar')) || formulario.getAttribute('data-confirmar');
    if (pregunta && !window.confirm(pregunta)) {
      evento.preventDefault();
      evento.stopImmediatePropagation();
    }
  }, true);

  document.addEventListener('change', function (evento) {
    var campo = evento.target;
    if (campo.hasAttribute && campo.hasAttribute('data-autoenviar') && campo.form) campo.form.submit();
  });

  document.addEventListener('click', function (evento) {
    if (!evento.target.closest) return;
    var cerrar = evento.target.closest('[data-quitar]');
    if (cerrar) {
      var contenedor = cerrar.closest(cerrar.getAttribute('data-quitar'));
      if (contenedor) contenedor.remove();
    }
    if (evento.target.closest('[data-imprimir]')) window.print();
  });
})();
