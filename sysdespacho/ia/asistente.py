"""Bucle de conversación con Groq y function calling (TA2), afinado para el plan gratuito.

- Solo se envían el mensaje de sistema y las últimas ``MAX_HISTORIAL`` entradas.
- Respuestas acotadas (``MAX_TOKENS``) y razonamiento "low" en los modelos gpt-oss.
- Si Groq responde 429 (límite por minuto), espera y reintenta; si sigue, da un mensaje amable.
"""

import time

from sysdespacho.ia.herramientas import HERRAMIENTAS, INSTRUCCIONES

MAX_RONDAS = 4          # máximo de idas y vueltas con herramientas por pregunta
MAX_HISTORIAL = 14      # mensajes de la conversación que se envían (además del de sistema)
MAX_TOKENS = 900
ESPERAS_429 = (2, 5)    # segundos entre reintentos si Groq limita


class LimiteGroq(RuntimeError):
    pass


def mensajes_iniciales():
    return [{"role": "system", "content": INSTRUCCIONES}]


def recortar(mensajes: list, maximo: int = MAX_HISTORIAL) -> list:
    """Sistema + últimos mensajes, empezando siempre en un mensaje del usuario
    (para no cortar una llamada a herramienta por la mitad)."""
    sistema, resto = mensajes[:1], mensajes[1:]
    if len(resto) <= maximo:
        return sistema + resto
    corte = len(resto) - maximo
    while corte < len(resto) and resto[corte].get("role") != "user":
        corte += 1
    return sistema + resto[corte:]


def _es_limite(error) -> bool:
    return type(error).__name__ == "RateLimitError" or getattr(error, "status_code", None) == 429


def _crear(cliente, **kwargs):
    for intento, espera in enumerate((*ESPERAS_429, None)):
        try:
            return cliente.chat.completions.create(**kwargs)
        except Exception as error:
            if not _es_limite(error):
                raise
            if espera is None:
                raise LimiteGroq("Groq está recibiendo muchas consultas en este minuto. "
                                 "Espera unos segundos y vuelve a preguntar.") from error
            time.sleep(espera)


def responder(cliente, modelo: str, mensajes: list, herramientas) -> tuple:
    """Agrega la respuesta a ``mensajes`` y devuelve (texto, ejecuciones)."""
    extra = {"reasoning_effort": "low"} if modelo.startswith("openai/gpt-oss") else {}
    ejecuciones = []
    for _ in range(MAX_RONDAS):
        respuesta = _crear(cliente, model=modelo, messages=recortar(mensajes), tools=HERRAMIENTAS,
                           tool_choice="auto", max_completion_tokens=MAX_TOKENS, temperature=0.3, **extra)
        mensaje = respuesta.choices[0].message
        if not mensaje.tool_calls:
            texto = mensaje.content or "No tengo una respuesta para eso. ¿Puedes reformular la pregunta?"
            mensajes.append({"role": "assistant", "content": texto})
            return texto, ejecuciones
        mensajes.append({
            "role": "assistant",
            "content": mensaje.content or "",
            "tool_calls": [{"id": l.id, "type": "function",
                            "function": {"name": l.function.name, "arguments": l.function.arguments}}
                           for l in mensaje.tool_calls],
        })
        for llamada in mensaje.tool_calls:
            try:
                resultado = herramientas.ejecutar(llamada.function.name, llamada.function.arguments)
            except ValueError as error:  # herramienta inexistente u otros datos inválidos
                resultado = f'{{"error": "{error}"}}'
            ejecuciones.append({"nombre": llamada.function.name,
                                "argumentos": llamada.function.arguments, "resultado": resultado})
            mensajes.append({"role": "tool", "tool_call_id": llamada.id,
                             "name": llamada.function.name, "content": resultado})
    texto = "No pude completar la consulta en pocos pasos. ¿Puedes reformularla?"
    mensajes.append({"role": "assistant", "content": texto})
    return texto, ejecuciones


def transcribir_audio(cliente, modelo_audio: str, archivo) -> str:
    """Transcribe audio en español con Whisper (Groq)."""
    contenido = archivo.getvalue() if hasattr(archivo, "getvalue") else archivo.read()
    transcripcion = cliente.audio.transcriptions.create(
        file=(getattr(archivo, "name", "audio.wav"), contenido), model=modelo_audio,
        prompt="El audio trata sobre despachos de contenedores. Los códigos usan el formato CONT-000.",
        language="es", response_format="json", temperature=0.0)
    return transcripcion.text.strip()
