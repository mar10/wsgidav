NT Domain Controller
====================

This domain controller checks user names and passwords against the accounts of
a Windows computer or a Windows domain. WsgiDAV must run on Windows for this.


Usage
-----
The `pywin32 <https://pypi.org/project/pywin32/>`_ package is required, and is
not installed together with WsgiDAV::

    $ pip install pywin32

Then enable the domain controller in the configuration file::

    http_authenticator:
        domain_controller: wsgidav.dc.nt_dc.NTDomainController
        accept_basic: true
        accept_digest: false
        default_to_digest: false

If no config file is used, pass ``--auth=nt`` on the command line instead::

    $ wsgidav --host=127.0.0.1 --port=8080 --root=C:/temp --auth=nt

Digest authentication is not possible, because Windows does not reveal the
passwords. Basic authentication sends them unencrypted, so use HTTPS if the
server can be reached from other computers.
See :doc:`user_guide_configure` for the SSL options.


Examples
--------
Users enter their name as ``user`` or as ``DOMAIN\user``.

If all users belong to the same domain, set ``preset_domain``, so they do not
have to type it. It replaces a domain that was entered by the user::

    nt_dc:
        preset_domain: MYDOMAIN

By default, WsgiDAV asks Windows for a domain controller. Set ``preset_server``
to use a specific one. The leading backslashes are part of the name::

    nt_dc:
        preset_domain: MYDOMAIN
        preset_server: '\\MYSERVER'


Module description
------------------
.. automodule::  wsgidav.dc.nt_dc
