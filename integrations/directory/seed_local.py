"""Создать синтетический каталог только на локальном стенде."""

import os

from ldap3 import Connection, Server
from ldap3.core.exceptions import LDAPEntryAlreadyExistsResult


def main():
    base = "dc=lr4,dc=test"
    server = Server("127.0.0.1", port=int(os.environ.get("LR4_LDAP_PORT", "53890")), connect_timeout=1)
    with Connection(server, user=f"cn=admin,{base}", password=os.environ["LR4_LDAP_ADMIN_PASSWORD"],
                    raise_exceptions=True) as connection:
        def add(dn, kind, attributes):
            try:
                connection.add(dn, kind, attributes=attributes)
            except LDAPEntryAlreadyExistsResult:
                pass

        add(f"cn=reader,{base}", ["organizationalRole", "simpleSecurityObject"],
            {"cn": "reader", "userPassword": os.environ["LR4_LDAP_PASSWORD"]})
        students = []
        for index in range(1, 31):
            name = f"student{index:02}"
            dn = f"cn={name},{base}"
            add(dn, ["inetOrgPerson"], {"cn": name, "sn": name, "ou": "Test Department",
                                       "mail": f"{name}@lr4.test", "displayName": f"Student {index:02}"})
            students.append(dn)
        add(f"cn=gr38,{base}", ["groupOfNames"], {"cn": "gr38", "member": students})


if __name__ == "__main__":
    main()
