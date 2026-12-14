"""Подключение к LDAP только для чтения."""

import os
import ssl
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from functools import wraps
from threading import BoundedSemaphore
from time import monotonic
from urllib.parse import urlsplit
from uuid import UUID

from django.views.decorators.debug import sensitive_variables
from ldap3 import AUTO_BIND_NONE, BASE, NONE, SUBTREE, Connection, Server, Tls
from ldap3.core.exceptions import LDAPException, LDAPNoSuchObjectResult
from ldap3.utils.conv import escape_filter_chars


class DirectoryUnavailable(Exception):
    def __init__(self):
        super().__init__("Сервис временно недоступен, повторите позже.")


@dataclass(frozen=True)
class DirectoryUser:
    guid: UUID
    email: str
    full_name: str
    department: str
    group_dns: tuple[str, ...]


@dataclass(frozen=True)
class DirectoryGroup:
    dn: str
    name: str


@dataclass(frozen=True)
class DirectoryResult:
    value: DirectoryUser | list | None = None
    unavailable: bool = False


_directory_workers = ThreadPoolExecutor(max_workers=4, thread_name_prefix="lr4-directory")
_directory_slots = BoundedSemaphore(4)


def _read_with_deadline(operation):
    @wraps(operation)
    def read(*args, **kwargs):
        if not _directory_slots.acquire(blocking=False):
            return DirectoryResult(unavailable=True)
        try:
            future = _directory_workers.submit(operation, *args, **kwargs)
        except RuntimeError:
            _directory_slots.release()
            return DirectoryResult(unavailable=True)
        future.add_done_callback(lambda _: _directory_slots.release())
        try:
            return DirectoryResult(value=future.result(timeout=1.8))
        except (DirectoryUnavailable, TimeoutError):
            future.cancel()
            return DirectoryResult(unavailable=True)

    return read


class LdapDirectory:
    @sensitive_variables()
    def __init__(self, *, server, bind_dn, password, base, guid_attribute, department_attribute, group_class):
        self._server = server
        self._bind_dn = bind_dn
        self._password = password
        self._base = base
        self._guid_attribute = guid_attribute
        self._department_attribute = department_attribute
        self._group_filter = f"(objectClass={escape_filter_chars(group_class)})"

    @contextmanager
    @sensitive_variables()
    def _bound(self):
        connection = Connection(
            self._server, user=self._bind_dn, password=self._password, read_only=True,
            auto_referrals=False, raise_exceptions=True, receive_timeout=1, auto_range=True,
            auto_bind=AUTO_BIND_NONE,
        )
        try:
            if not connection.bind():
                raise DirectoryUnavailable
            yield connection
        except (LDAPException, OSError) as error:
            raise DirectoryUnavailable from error
        finally:
            if not connection.closed:
                try:
                    connection.unbind()
                except (LDAPException, OSError):
                    pass

    @staticmethod
    def _entries(connection, base, query, attributes, scope=SUBTREE):
        entries = []
        cookie = None
        deadline = monotonic() + 1.8
        while monotonic() < deadline:
            connection.search(base, query, search_scope=scope, attributes=attributes,
                              paged_size=200, paged_cookie=cookie, time_limit=1)
            if connection.result["result"] != 0:
                raise DirectoryUnavailable
            entries.extend(entry for entry in connection.response if entry["type"] == "searchResEntry")
            page = connection.result.get("controls", {}).get("1.2.840.113556.1.4.319", {})
            cookie = page.get("value", {}).get("cookie")
            if not cookie:
                return entries
        raise DirectoryUnavailable

    @staticmethod
    def _values(entry, attribute, *, raw=False):
        results = entry["raw_attributes" if raw else "attributes"]
        for key, value in results.items():
            if key.casefold() == attribute.casefold():
                return value if isinstance(value, list) else [value]
        return []

    @property
    def _user_attributes(self):
        return ["mail", "displayName", "cn", self._guid_attribute, self._department_attribute]

    def _user(self, entry, group_dns):
        try:
            raw = self._values(entry, self._guid_attribute, raw=True)[0]
            guid = UUID(bytes_le=raw) if self._guid_attribute.casefold() == "objectguid" else UUID(raw.decode("ascii"))
            name = self._values(entry, "displayName") or self._values(entry, "cn")
            return DirectoryUser(
                guid=guid, email=self._values(entry, "mail")[0], full_name=name[0],
                department=(self._values(entry, self._department_attribute) or [""])[0], group_dns=tuple(group_dns),
            )
        except (IndexError, ValueError, UnicodeError) as error:
            raise DirectoryUnavailable from error

    @_read_with_deadline
    def find_user(self, email):
        query = f"(&(objectClass=person)(mail={escape_filter_chars(email)}))"
        with self._bound() as connection:
            entries = self._entries(connection, self._base, query, self._user_attributes)
            if len(entries) != 1:
                return None
            entry = entries[0]
            filter_ = f"(&{self._group_filter}(member={escape_filter_chars(entry['dn'])}))"
            groups = self._entries(connection, self._base, filter_, ["cn"])
            return self._user(entry, [group["dn"] for group in groups])

    @_read_with_deadline
    def list_groups(self):
        with self._bound() as connection:
            groups = self._entries(connection, self._base, self._group_filter, ["cn"])
            return [DirectoryGroup(group["dn"], (self._values(group, "cn") or [group["dn"]])[0]) for group in groups]

    @_read_with_deadline
    def get_group_members(self, group_dn):
        deadline = monotonic() + 1.8
        with self._bound() as connection:
            try:
                groups = self._entries(connection, group_dn, self._group_filter, ["member"], BASE)
            except LDAPNoSuchObjectResult:
                return []
            if not groups:
                return []
            people = []
            for full_dn in self._values(groups[0], "member"):
                if monotonic() >= deadline:
                    raise DirectoryUnavailable
                entries = self._entries(connection, full_dn, "(&(objectClass=person)(mail=*))", self._user_attributes, BASE)
                people.extend(self._user(entry, [group_dn]) for entry in entries)
            return people


@sensitive_variables()
def directory_from_environment():
    try:
        address = urlsplit(os.environ["LR4_LDAP_URL"])
        if not address.hostname or address.username is not None:
            raise DirectoryUnavailable
        local = address.hostname in {"127.0.0.1", "::1", "localhost"}
        if address.scheme != "ldaps" and not (local and address.scheme == "ldap"):
            raise DirectoryUnavailable
        use_ssl = address.scheme == "ldaps"
        server = Server(
            address.hostname, port=address.port, use_ssl=use_ssl, get_info=NONE,
            tls=Tls(validate=ssl.CERT_REQUIRED, ca_certs_file=os.environ.get("LR4_LDAP_CA")) if use_ssl else None,
            connect_timeout=0.8,
        )
        password = os.environ["LR4_LDAP_PASSWORD"]
        if not password or not os.environ["LR4_LDAP_BIND_DN"] or not os.environ["LR4_LDAP_BASE"]:
            raise DirectoryUnavailable
        return LdapDirectory(
            server=server, bind_dn=os.environ["LR4_LDAP_BIND_DN"], password=password, base=os.environ["LR4_LDAP_BASE"],
            guid_attribute=os.environ.get("LR4_LDAP_GUID_ATTRIBUTE", "objectGUID"),
            department_attribute=os.environ.get("LR4_LDAP_DEPARTMENT_ATTRIBUTE", "department"),
            group_class=os.environ.get("LR4_LDAP_GROUP_CLASS", "group"),
        )
    except (KeyError, ValueError, LDAPException) as error:
        raise DirectoryUnavailable from error
