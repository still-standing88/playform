import asyncio
import ipaddress

from . import dlna, google


def local_host(host):
    try:
        # IPv6 zone identifiers identify the interface for link-local routes;
        # ip_address parses the address itself without that suffix.
        address = ipaddress.ip_address(host.split("%", 1)[0])
    except (ValueError, TypeError, AttributeError):
        return False
    return (address.is_private or address.is_link_local) and not (
        address.is_loopback or address.is_unspecified or address.is_reserved or address.is_multicast)


async def discover():
    devices, unavailable = [], []
    jobs = [asyncio.to_thread(google.discover), dlna.discover()]
    results = await asyncio.gather(*jobs, return_exceptions=True)
    for label, result in zip(["Google Cast", "DLNA"], results):
        if isinstance(result, Exception):
            unavailable.append(label)
        else:
            devices.extend(d for d in result if local_host(d.host))
    return sorted(set(devices), key=lambda d: (d.name.casefold(), d.kind)), unavailable
