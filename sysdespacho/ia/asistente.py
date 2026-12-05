"""Bucle de conversación con Groq y function calling (TA2), afinado para el plan gratuito.

- Solo se envían el mensaje de sistema y las últimas ``MAX_HISTORIAL`` entradas.
- Respuestas acotadas (``MAX_TOKENS``) y razonamiento "low" en los modelos gpt-oss.
- Si Groq responde 429 (límite por minuto), espera y reintenta; si sigue, da un mensaje amable.
"""

import time

from sysdespacho.ia.herramientas import HERRAMIENTAS, INSTRUCCIONES

MAX_RONDAS = 4          # máximo de idas y vueltas con herramientas por pregunta
MAX_HISTORIAL = 10      # mensajes de la conversación que se envían (además del de sistema)
MAX_TOKENS = 700
ESPERAS_429 = (3, 6, 10)  # si los 2 modelos están limitados: espera y reintenta (≈19 s máx.)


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


def _es_llamada_mal_formada(error) -> bool:
    """Groq responde 400 'tool_use_failed' cuando el modelo escribe argumentos que no son JSON."""
    return getattr(error, "status_code", None) == 400 and "tool_use_failed" in str(error)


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


def _con_contexto(mensajes: list, contexto: str) -> list:
    """Inserta los datos en vivo después del mensaje de sistema (no se guardan en el historial)."""
    recortados = recortar(mensajes)
    if not contexto:
        return recortados
    return recortados[:1] + [{"role": "system", "content": contexto}] + recortados[1:]


def _crear_con_respaldo(cliente, modelos, **kwargs):
    """Si un modelo llega a su límite por minuto, pasa al otro de inmediato (cada modelo tiene su
    propia cuota en Groq). Solo si todos están limitados, espera unos segundos y reintenta."""
    modelos = [m for m in modelos if m]
    for espera in (0, *ESPERAS_429):
        if espera:
            time.sleep(espera)
        mal_formadas = 0
        for modelo in modelos:
            extra = {"reasoning_effort": "low"} if modelo.startswith("openai/gpt-oss") else {}
            try:
                return cliente.chat.completions.create(model=modelo, **kwargs, **extra)
            except Exception as error:
                if _es_llamada_mal_formada(error):
                    mal_formadas += 1  # el modelo armó mal los argumentos: prueba con el otro modelo
                    continue
                if not _es_limite(error):
                    raise
        if mal_formadas == len(modelos):
            raise LimiteGroq("No pude interpretar bien los datos. Escríbelos así: "
                             "contenedor, cliente, destino, hora de salida (ej. 16:50) y valor en US$.")
    raise LimiteGroq("Groq está recibiendo muchas consultas en este minuto. "
                     "Espera unos segundos y vuelve a preguntar.")


def responder(cliente, modelo: str, mensajes: list, herramientas, contexto: str = "",
              modelo_respaldo: str = "") -> tuple:
    """Agrega la respuesta a ``mensajes`` y devuelve (texto, ejecuciones)."""
    modelos = [modelo] + ([modelo_respaldo] if modelo_respaldo and modelo_respaldo != modelo else [])
    ejecuciones = []
    for _ in range(MAX_RONDAS):
        respuesta = _crear_con_respaldo(cliente, modelos, messages=_con_contexto(mensajes, contexto),
                                        tools=HERRAMIENTAS, tool_choice="auto",
                                        max_completion_tokens=MAX_TOKENS, temperature=0.3)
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
