# API user: VLAN types and colours from the switch

SNMP does not carry the type ("Audio Dante", ...) and colour of a VLAN. With a **read-only user** on the switches the
app reads both over the switch's web interface. Optional; NETGEAR AV Line M4250, M4300 and M4350.

Steps tried with app 0.3.0-beta. Models and firmware may differ. What was not tried is listed at the end.

## 1. Switch: enable SSH

You need a command line on the switch once, for example over Telnet. In the examples `#` is the privileged mode, which
you reach with `enable`.

```
enable
show ip ssh
```

`Administrative Mode` says whether SSH is on. If it is off:

```
ip ssh server enable
show ip ssh
```

`Operational Mode` must be `Enabled` and `Keys Present` must list a key.

To switch SSH off again: `no ip ssh server enable`, then answer `y`.

## 2. Switch: add the read-only user

Sign in over SSH with an administrator account:

```bash
ssh admin@<switch-ip>
```

```
enable
configure
username apiview level 1 password
```

Type the password twice when asked. **Of the special characters only `!@#$%^&*()` are accepted**; a `-`, for example,
is refused (`Unable to set the password`). The name `apiview` is an example.

```
exit
show users
write memory
```

`show users` must list the user as `Privilege-1`. `write memory` asks for `y`; without it the user is gone after a
restart of the switch.

To remove the user: `configure`, `no username apiview`, `exit`, `write memory`.

**What this user cannot do** (tried): on the command line `enable` is refused, so nothing can be configured; a change
sent over the web interface is refused (`403 Forbidden`).

## 3. App: enter and test the user

The app server must reach the switch on **TCP 4443**. The switch must have been read over SNMP before. As an
administrator:

1. *Admin > Baseline > SNMP*, card **API user (VLAN types and colours)**.
2. Enter *User* and *Password*.
3. At *Test with switch* choose a switch and press **Test**. It answers `It works.` and lists VLAN, name, type and
   colour. Test saves nothing.
4. Press **Save**. The card shows `Saved`.

One user and password are used for all switches, so create the same user on each of them.

**VLAN types**, next to *Test*, lists what the chosen switch offers and what each type sets (IGMP, QoS, PTP, frame
size …). It signs in with the **saved** user, reads the list then and stores nothing: another firmware may offer others.

## 4. App: read types and colours

Open the page of a switch and press **↻ Refresh** in the *Front panel* card.

**The Refresh button at the top of the other pages does not read them.**

- The port colours and the VLAN list of a port then show the colour and type.
- *Admin > Baseline > SNMP* shows the result below the *Test* button, for example `Stage left: 5 VLAN colours read`. The
  default VLAN is not counted: it keeps the app's own colour.
- The overview page *VLANs* shows them too (not in 0.3.0-beta). Where two sites differ, choose one site to see its own.

## From the program code, not tried

- A colour chosen by hand stays; the colour from the switch does not replace it.
- A switch is read at most once in 30 seconds.
- The password is stored encrypted. Each switch's certificate is remembered at the first **Refresh**; if it changes,
  the sign-in is refused before the password is sent: press **Forget certificates**.
- **Remove** deletes the user from the app (not from the switch).

Also not tried: SSH from a factory-new switch. If `Keys Present` is empty, the CLI offers `crypto key generate rsa`
in `configure` mode.
