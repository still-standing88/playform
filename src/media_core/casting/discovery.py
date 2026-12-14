import asyncio
import ipaddress

from . import dlna, google


def local_host(host):
    try:
        address = ipaddress.IPv4Address(host)
    except (ValueError, TypeError):
        return False
    return address.is_private and not (address.is_loopback or address.is_unspecified
                                       or address.is_reserved or address.is_multicast)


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
