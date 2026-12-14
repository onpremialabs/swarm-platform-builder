// Mensajes de Publicaciones. main.jsx los entrega al builder con
// `registerMessages(NAMESPACE, MESSAGES)`; el builder no los importa.
import es from './es.json';
import en from './en.json';

export const NAMESPACE = 'publicaciones';
export const MESSAGES = { es, en };
