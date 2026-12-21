import aio_pika
from aiormq.abc import DeliveredMessage
from pydantic import BaseModel

from .client import RabbitClient


async def publish(client: RabbitClient, event: BaseModel, routing_key: str) -> None:
    """Publishes a validated event as JSON on the events exchange."""
    exchange = await client.declare_events_exchange()
    message = aio_pika.Message(
        body=event.model_dump_json().encode(),
        content_type="application/json",
        delivery_mode=aio_pika.DeliveryMode.PERSISTENT,
    )
    await exchange.publish(message, routing_key=routing_key)


async def send_to_device(client: RabbitClient, routing_key: str, text: str) -> bool:
    """Sends a plain-text MQTT command; False when no device is subscribed, so nothing was delivered."""
    exchange = await client.get_device_exchange()
    # Mandatory and not persistent: a command for a device that's offline must fail now, never run later
    result = await exchange.publish(aio_pika.Message(body=text.encode()), routing_key=routing_key, mandatory=True)
    return not isinstance(result, DeliveredMessage)
