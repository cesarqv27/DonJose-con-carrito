function confirmarEliminar() {
  return confirm('¿Seguro que quieres eliminar este registro? Esta acción no se puede deshacer.');
}
// Auto-ocultar alertas después de 4s
document.querySelectorAll('.alert').forEach(el => {
  setTimeout(() => { el.style.transition = 'opacity .5s'; el.style.opacity = '0';
    setTimeout(() => el.remove(), 500); }, 4000);
});
