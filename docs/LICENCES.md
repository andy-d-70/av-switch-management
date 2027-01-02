# Licences

AV Switch Management System is licensed under the Apache License 2.0 (file LICENSE). It is built from the parts below.
The full licence texts of the Windows app are in app\THIRD-PARTY-NOTICES.txt, python\LICENSE.txt and each package's own
folder. On Linux the packages are fetched at installation and carry their licence files with them.

## Python packages (Linux and Windows)

- annotated-doc 0.0.7: MIT
- annotated-types 0.8.0: MIT
- anyio 4.17.0: MIT
- bcrypt 5.1.0: Apache-2.0
- cffi 2.1.1: MIT-0
- click 8.5.1: BSD-3-Clause
- cryptography 51.0.1: Apache-2.0 OR BSD-3-Clause
- fastapi 0.168.1: MIT
- h11 0.16.0: MIT
- idna 3.22: BSD-3-Clause
- opentelemetry-api 1.46.1: Apache-2.0
- pyasn1 0.6.5: BSD-2-Clause
- pycparser 3.12: BSD-3-Clause
- pydantic 2.14.4: MIT
- pydantic_core 2.50.5: MIT
- PyJWT 2.15.1: MIT
- pysnmp 7.1.38: BSD-2-Clause
- PyYAML 6.0.5: MIT
- segno 1.6.6: BSD-3-Clause
- starlette 1.11.2: BSD-3-Clause
- typing-inspection 0.4.5: MIT
- typing_extensions 4.16.0: PSF-2.0
- uvicorn 0.57.0: BSD-3-Clause

## In the Windows app only

- colorama 0.4.6: BSD-3-Clause
- Python 3.13: PSF License, with OpenSSL (Apache-2.0), SQLite (public domain), zlib (Zlib), libffi (MIT), expat (MIT),
  bzip2 (bzip2 licence), XZ (public domain / 0BSD), libmpdec (BSD-2-Clause)
- libyaml, inside PyYAML: MIT
- Rust crates, inside bcrypt, cryptography and pydantic_core: MIT, Apache-2.0, BSD, Zlib, Unicode-3.0 (where a crate
  offers a choice that includes a copyleft licence, the permissive one is used)
- Go runtime, inside AVSwitch.exe and the SNMP reader: BSD-3-Clause
- gosnmp 1.47.0, inside the SNMP reader: BSD-2-Clause, with parts from the Go authors under BSD-3-Clause
- Microsoft Visual C++ runtime and Microsoft Distributable Code: Microsoft's terms, see below
- IEEE OUI public listing (vendor names), from Debian's package ieee-data: public domain

## SNMP reader (Linux, compiled on your server by install.sh)

- gosnmp 1.47.0: BSD-2-Clause, with parts from the Go authors under BSD-3-Clause
- Go runtime and standard library: BSD-3-Clause

The compiler is the distribution's Go package. tools/build_reader.sh puts the licence texts next to the program, in bin/.

## Used on a Linux server, installed by the system and not passed on by this project

- python3, apache2-utils, openssl, logrotate, ieee-data: from Debian or Ubuntu, each under its own licence (logrotate is
  GPL). nodejs, only where the tests are run.

## Conditions

- The licences above allow passing the program on, free or not. Their copyright notices and licence texts must go with it.
- The Windows app also carries Microsoft code. Whoever passes it on must hold to the terms in its README.txt: keep
  Microsoft's notices, do not use its trademarks, run that code only on Microsoft platforms, no malicious use.
- NETGEAR, Dante, Microsoft and other names are trademarks of their owners. This project is independent and not affiliated
  with or endorsed by them.
