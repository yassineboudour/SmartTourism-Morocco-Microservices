"""Shared runtime settings, proxy IP validation and NUL-character guards."""
from dataclasses import dataclass, field
import ipaddress
import os

IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network


def reject_nul(value: str | None) -> str | None:
    """Reject embedded NUL bytes early so Pydantic returns HTTP 422 instead of 503."""
    if value is not None and "\x00" in value:
        raise ValueError("NUL character is not allowed")
    return value


def parse_trusted_proxies(entries: tuple[str, ...]) -> tuple[IPNetwork, ...]:
    """Parse explicit IP addresses or CIDRs allowed to supply X-Forwarded-For."""
    networks: list[IPNetwork] = []
    for raw in entries:
        value = raw.strip()
        if not value:
            continue
        if value == "*":
            raise ValueError("TOURISM_TRUSTED_PROXIES must not contain '*'")
        try:
            network = ipaddress.ip_network(value, strict=False)
        except ValueError as error:
            raise ValueError(f"Invalid trusted proxy entry: {value}") from error
        if network.prefixlen == 0:
            raise ValueError("TOURISM_TRUSTED_PROXIES must not allow 0.0.0.0/0 or ::/0")
        networks.append(network)
    return tuple(networks)


def resolve_client_ip(request, trusted_networks: tuple[IPNetwork, ...] = ()) -> str:
    """Resolve client IP without trusting spoofable X-Forwarded-For headers."""
    peer = request.client.host if request.client else "local"
    if not trusted_networks:
        return peer
    try:
        peer_ip = ipaddress.ip_address(peer)
    except ValueError:
        return peer
    if not any(peer_ip in net for net in trusted_networks):
        return peer

    forwarded = request.headers.get("x-forwarded-for", "")
    if not forwarded:
        return peer

    valid_ips: list[ipaddress.IPv4Address | ipaddress.IPv6Address] = []
    for token in reversed(forwarded.split(",")):
        candidate = token.strip()
        if not candidate:
            continue
        try:
            parsed = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        valid_ips.append(parsed)
        if not any(parsed in net for net in trusted_networks):
            return str(parsed)
    return str(valid_ips[-1]) if valid_ips else peer


def _parse_bool(value: str | None, default: bool) -> bool:
    if value is None or value.strip() == "":
        return default
    lowered = value.strip().lower()
    if lowered in {"1", "true", "yes", "on"}:
        return True
    if lowered in {"0", "false", "no", "off"}:
        return False
    raise ValueError(f"Invalid boolean value: {value}")


@dataclass(frozen=True)
class ServiceSettings:
    origins: tuple[str, ...] = field(default_factory=tuple)
    timeout: float = 90.0
    publish_guide_names: bool = False
    body_limit: int = 16_384
    trusted_proxies: tuple[str, ...] = field(default_factory=tuple)
    enable_docs: bool = True
    metrics_token: str = ""
    metrics_loopback_only: bool = False
    internal_service_token: str = ""
    auth_service_url: str = ""
    catalogue_service_url: str = ""
    planner_ml_url: str = ""
    ai_rag_url: str = ""

    @classmethod
    def from_env(cls):
        origins = tuple(
            value.strip() for value in os.getenv("TOURISM_CORS_ORIGINS", "").split(",") if value.strip()
        )
        if "*" in origins or any(not value.startswith(("http://", "https://")) for value in origins):
            raise ValueError("Use explicit HTTP origins for CORS")
        timeout = float(os.getenv("TOURISM_LLM_TIMEOUT", "90"))
        if not 1 <= timeout <= 180:
            raise ValueError("TOURISM_LLM_TIMEOUT must be between 1 and 180 seconds")
        trusted_proxies = tuple(
            value.strip() for value in os.getenv("TOURISM_TRUSTED_PROXIES", "").split(",") if value.strip()
        )
        parse_trusted_proxies(trusted_proxies)
        metrics_token = os.getenv("TOURISM_METRICS_TOKEN", "").strip()
        if metrics_token and len(metrics_token) < 16:
            raise ValueError("TOURISM_METRICS_TOKEN must be at least 16 characters")
        internal_token = os.getenv("INTERNAL_SERVICE_TOKEN", "").strip()
        if internal_token and len(internal_token) < 16:
            raise ValueError("INTERNAL_SERVICE_TOKEN must be at least 16 characters")
        return cls(
            origins=origins,
            timeout=timeout,
            publish_guide_names=os.getenv("TOURISM_PUBLISH_GUIDE_NAMES") == "1",
            trusted_proxies=trusted_proxies,
            enable_docs=_parse_bool(os.getenv("TOURISM_ENABLE_DOCS"), default=True),
            metrics_token=metrics_token,
            metrics_loopback_only=_parse_bool(os.getenv("TOURISM_METRICS_LOOPBACK_ONLY"), default=False),
            internal_service_token=internal_token,
            auth_service_url=os.getenv("AUTH_SERVICE_URL", "").strip().rstrip("/"),
            catalogue_service_url=os.getenv("CATALOGUE_SERVICE_URL", "").strip().rstrip("/"),
            planner_ml_url=os.getenv("PLANNER_ML_URL", "").strip().rstrip("/"),
            ai_rag_url=os.getenv("AI_RAG_URL", "").strip().rstrip("/"),
        )
