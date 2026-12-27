#!/usr/bin/env python3
"""Closure batch 33 track D: Audio enumeration audit.

Closes the named MPEG-audio tails (Layer I/II,
free-format, CRC verification) in std/audio.yev.
Embedded fixtures were generated with ffmpeg 9.1
(2026-12-27): native mp2 encoder (tables a/b/c/d),
libtwolame (LSF, joint stereo, CRC error protection),
libshine (Layer III base for the handcrafted CRC
stream). Layer I fixtures are handcrafted valid
frames (ffmpeg has no Layer I encoder; its mp1
decoder is the oracle). Free-format fixtures are the
same streams with bitrate index 0 (ffmpeg's probe
rejects free-format files, so the oracle is PCM
equality with the nominal-bitrate stream). When
ffmpeg is present each decodable fixture is also
decoded by ffmpeg and compared with YEV PCM
(correlation / RMS / max diff); otherwise the
deterministic YEV facts are asserted.
"""
import base64, math, os, shutil, struct, subprocess, sys, wave
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
YEVC = ROOT / "target" / "release" / "yevc"
CHECKS = 0
FAILURES = []

def check(cond, label):
    global CHECKS
    CHECKS += 1
    if cond:
        print(f"ok {CHECKS} - {label}")
    else:
        FAILURES.append(label)
        print(f"FAIL {CHECKS} - {label}")

FIXTURES = {
    "mp2_stereo_192k_48k": (
        "//2kBFUzM0QiRDMiMzMzbbbkbJAAAAAAAACuDM////////MRVlMcv1Ys4dway1iyfx2h0e0l1izj"
        "wgynwkyl0i1p2m1n0k0qzozp1m0q0o0pvnvpwnwffffffd3d3d3d3WxbHz5bFsbbbfPm22222222"
        "2222222221sWxtttrX33n3onaXd3d3d0bRt8+WxbG223z5ttttttttttttttttttG0babaa15ntD"
        "mYuZ21N1N1SVKCBGPY8TCZo0zGYebzCwWYjEtGwmUyeiOEKRIxrAnqQ1lnDFiHmHWxbHz5bFsbbb"
        "fPm222223G22222202221rWxNptreiUCr2nwlwOh+eD6Pq08jRkazUUK4SMVMtyS22uSspFGNt1x"
        "h4YJIzr54FjAltXih3d3cw1irPrDnFJRMapLrUaZhelU0lkJQLldtKta2gUc6w0DzShLKoeZ3d4N"
        "xCd8JdLNKcTTTU6okUmZnLEnNEkSpnE3FedMEi+mvlKDdRjQt2d3dzTWxy+dGNWmGY9dF1FtwPVv"
        "N2V0ElG2TQZ1fMKCvkbisyp8z09ClKoRzg6a5YsZIglm2kqNiLSF0kjjjlaTScsTH8ZikUtRAk8T"
        "zJga1GiFYAboyX86IW/TNT3JKi3C2E7NLW7HWwiY3XDTQMFEjWizfcVnMJbDlYH4X6K99VcZyISw"
        "8jrUKsJlCx3RTJ0olrVyN+kSBRBjqAC60rXWIZloiH1q0Okml/X9BhKbSdZhKUJjjkVsTLDYssrQ"
        "5ckEStRA//2kBGZDM0QzREQyMzMzbbbkbJAAAAAAAACqqqqqmqqqqqMSlM22y1z1z00zwzwzy211"
        "z00zz10zyvvvv2iF5adOxUZcBhDmpcLSW4lCM0DYRdCenRKNOh2OV1VyhpI2uJs+aKBJWdflokt2"
        "FP2jFVXolYIRbMtamB0R4P6kjDalgm27I3JHHCUSXDlFZHBoFG2t1wDjbqT6joczxMuYaso0xwxE"
        "J/ybYHKeSTQTTsklkjaCDcsSaMqiwCDnUT2a2B+IqZOKg7l0TUZiKFYhXVUUIdL5muNhph5uJtu1"
        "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"
        "0mICAZKQhiu0om2t"),
    "mp2_mono_64k_32k": (
        "//1IxFM0JDIzNttkAAAArz///881RlnF7DV3OHSDKTOLabWTWjObWjWfCi99993d3dbHy2Nt8222"
        "22222222219993d3hG3y2Nt82222222222201uLxmd91SgjHmZpmHmDmJsJkRUJEXou7uXVbHy2N"
        "t82222220222022p9RVECc+3kZVFyXEno5MkbaASRrMTxWrO1tHzoJGaaAVLbIWc0SyToPZHKqDB"
        "GnySpKFG2hrZEmrWiQTGOY40EFoyn0HolLDY1I44yo6QSRfgLxovupoiE5kvOsIxI7cCbGkCVEbB"
        "fIdQBGn7jxKEyiVbY6EHHEgFFy0gUM500nU5gJKza3HHqyJKQQRrsLqLvsZCkrkNpqMSw9LIWs42"
        "yRoA//1IxGM0NDIzNtxkAAAAquqqso81jPPbXXLLbXXPTbPfS+8tVf2qmJtjWorbD2NkyWSNJVwq"
        "0VBVnFCrPeo1G5iIZCGGu3SolzN+yRr0G21lZCMy4LESjo1lqSVslS0wEFBFHm0aCSohFYibNdwl"
        "uV10MNo/kVA7xCi0VurXQokBYqKtKTS1hXM8yxfyNxXkSpNE4pzZM40gF2NRpJxayTpg4tuKCkNV"
        "abVhD2JE3Q2YoOwbCTol3CHF5tm3hHkRhSjMuyPNlvQtgTrqWq3auYrK2l+TTsRpNWyMtZorgDp+"
        "qzqKm9qy4oZRTlRRi2V1IyYpAjoV6DNWbkGjg4aRSiGFO3SRlNZGSRraij1RoJNYkm2SL9uIS2RR"
        "p5wtijcA//1IxGM0NEIzRtxkAAAAqqqqqo81jPPXTLPbXXPTO++ad4oLLWqg2p6GWkampB7lKDlQ"
        "ZE5C+RsXmyqQQyNm6W4NgzBdCRG2hKF8TBxDiQohTcnIHX5TKrtutBxxEQje2S7ocRmtGm6HV+ka"
        "GyuutIMtWAk6CdS13duY2tWGVjR4xgunJGk5QoJUar9UqiJukbUnQr0rdMM1xxIuRBijfOK9K1Xu"
        "LG24pRicKKy8lVLOcSshRDbUWVUIJnwSNF0e1toui3Shay3CTo806aCS0iKssQZyMNbbgOxhtRDy"
        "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"),
    "mp2_stereo_32k_48k": (
        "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"
        "ax8mvjNa2HThfHa1tWh0RoYxAAAA"),
    "mp2_table_b": (
        "//3ABHdVVWZVZmZVVVVm2t121bSAAAAAAAAAD/qqqqqqr/D/pE5E5M5M48889BA8800008800448"
        "9IxIxI5I5E5FE5FE5E5I5I489/f39/f3999999999999973ve93d3d73ve973ve93d3d3d3d3d3d"
        "73ve973ve93d3d73u7ve973ve93dttt8+f4B+f4B+ffhffhffdffde973vd3d3e9z3ue+D3wd3d3"
        "d3d3d3d3e973ve973vd3d3e9ruz3xe+L3ud3bbbfPoF8mYF8mX8dX8dYE74E72xQ2KHqnqnIK5BY"
        "UfCj4eYeWZ2Z2e2e3Q66HXSo6VGg2g2lcxO7d3bvJPoTmi0VSozbvozbvo8/k8/lY0dY0eha0LUZ"
        "YZaZnzM+N0Ruh0d0d9Z9ZohohimsU0RMCJhOZOZ3MNuQFaAreAzgUjEZw4hY59hY59alcalctWtt"
        "WtLBhYMlElEexT2Kct7lvtmtmeUeUCFCFjl0cu56XPSVIVI6zHLYqTFSdnsp2bbbp05CZ65CZ64K"
        "pYKpXHUXHUawhWEJsJsBzQOaAraFbYhohqhKhGhGhLORZyFQGqAzaDaIMjDQabzTfJsIaE0mj5+H"
        "ShSHShR9ot9ot99d99dVjKsYigii9mXsyblzctmNmNptptGZGYDqAdRjiscVZVZVL7I9SpOVJ0tC"
        "adiMS5cq39Jq39JPcbPcbXXPXXPbTradqKqKHFY4rohdELNmNmuWuWqJqJS9qXtol9Evg1g1Phx2"
        "14wvGEHhhwqdTGjYOlp4Olpz5Lz5LwnmgnmjGwY2K0605yXOS3vK95XaHaFd1d2xmxktclrn3S+6"
        "dd9dzKYaM9+3v3KGYfGw2KlQ3QXs3QXtY+9Y++CqqCqq1m2s27e7eVVSqpE5InJIZIbnXnVmZmZj"
        "JMZJ76vfV3V3VFpHUZPPJ5zMiTRuNyBAlbxPlbxPmn8mn82jf2jffiT8SOnOnQ7aHbm403G0303d"
        "FdFdrdrgqEFQlmcszllllYpzI/ky8mUJPiXbTaJEo/Up4/Up2kp2kp714L14GWeyz5PZPTygeUFT"
        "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"
        "aArQGDEwYlZdZcmkmk3c3eGWwy22623V0t0tFEIohq4tXFhXMK6Gw127nqw5nqw5ONsONsajnajn"
        "bG7Y3Z0Z0pZtLNvON5x6H6HZlZllKlKUdyjujLMZZYmYmdaTrSopVFKtd1ruWSyTJulHjulHjn50"
        "3504FmYFmUOih0VNVNUQYiDEOahzYWIWJiZiXmHmFTIqZCisUVrWrWpzhOcE4OnB3Ik5EkgkHz49"
        "vjU9vjVC8dC8eNZiNZgPcB7irmrk4HHA5zEOYiYSYRYpYqFSFRcirkV6IPRBZZZZcnrk+ObRzbw9"
        "eHplMqlSeVmEeVmEjDWjDWWndWndpFdIraXaXTGSYyE2YmzxWxWeFeFZIZImmE0wlE0omgsgsmvE"
        "14fOj50hSsKVrlcq1YW9t4W9t6Y1aY1Y66o66oPDB4WzmzuGvw17FfYr7mrmntHtJiJiBWoK1K4r"
        "XFQeQeXRi6MaQbSDbPjZ8TEYoUI/q/s/q/u3aG3aGiC+iC94bPDZqdqd7pPdJt7tvdltltmZmZnN"
        "nN9ZvrOKWxS03c3eV1SupkLMhaC4wXFGIzfvmZk1mZk104U04Upfjpfjc5jnMlXlXPR56Pe973va"
        "lal6Y6YaZaZZWTKy5aXLSWtWtwZGDIfRz6Ohm8M3cTiNGn5nP35nPzSsjSsmKrmKrpqnNU1VlVtu"
        "ftz7sddjlXVXWVmVkbEbGvi18XzS+aXjnjkFUgqnSa6TbPrZ9XW66VKPqsaPqsZtZhtZhyNhyNjN"
        "mZsyIeIdLFJYqjC0YVWdWcGUGWJaJbEFYgqfnz8+9O9NgWMCy04WnB1IOpCmUxMmVCsEVCsEnjJn"
        "jJyGZyGZW+C3wRYRYguMFxRFiIsZ2Z2s4s4bpbpJdRLqvCN4RazazotVFqayTWSojNEZabTfv//9"
        "wgR3VVVmVWZmVVVVZtrdtto0gAAAAAAAAAqqqqqqqlqqqlOOOOOOOOPPPPOOPPOOOOOOROROPPNN"
        "OOOOOOOSOSh5ZEh5ZESRaSRa2kk2kko9lHsZqZqnnU86JZxLOdxdxuFuFepepnSs6V9unt0OlOlE"
        "qAlQO5R3Kg98HvW2NuHFWRotWRosbLEbLDNyzNy2VXyq+5O5LzDeYbJNZJq0S0TMjMgQwQ1FToqe"
        "bMzZgXAXEJyhOS2QWyEGNgxqpQNQoHJJJHJJJjidjidSRDSRDmxc2LOYOYg9sHtNVxquOGOGipip"
        "dndnaprVNIpxFOululS5aXL05+nPM2hm0aJmQoTnBwbnBwazd6zd+scmscjXOa51SdSdQvqF5KLJ"
        "Rdq1qzZTZVg9g8FugtyKORR1OtOq4CXASDMQZiG3Q27dFujR1r7O1r7OsRosRogf0gf0XzK+Z1w1"
        "weDDwYTh6cPkmkm3F3FhIhIVCSoSZDrIdZ1Z1i+UXyQJyBOupl1Mmqy4MFfAP9fAP8sj0sj0LU0L"
        "U03sm9klUlT5wfOEFvgt7JbJZhZhdsdsaoSVCTWga0GxexZ6WPSz6ifUVZSrKSNJqlST0SQT0SQX"
        "LcXLczYRzYRjNUZqRdRdNA5oHdNbprpxpxbDbDmgmgwtWFqdPDp44X4XQ2iG0muM1xO8p3leBZ3b"
        "snWxEnWxEq88q869Cq9Cr3we+AzQzT5WfK1ZWrKxs5s43Y3cHMHJ6lPUog5EHOs+s6WMSxmGrw1Z"
        "7NPZpkpqvXYq1XYq1X4vS4vSeykeykWhq0NOTOToqtFVeezz21G1Gi3i3p4p4k5knMfZ77Pipipc"
        "mLkxs9lnsqxtWNMBorl1a981a980jFEjFD+bL+bKcVTitPFPEnRk6MKuhVyi6i6RSRWrGrEBygOW"
        "6U3Sg3w31HJo5M3tm9sQbiDcth2nTmZO1mZO1fXmfXmNQvNQvE9wnuSHSHe6z3WtJNpJN0N01p1p"
        "iXiXdSbqTrB9YPijijZKLJRXmK8xMlxkuNRtBQsS1ssS1ssC3UC3UM7kM7mql1UsAkAl76vfUTBi"
        "YOjWjTrDrDI7I6mtU1uZ0zOlrNrLoudFzFRYqLHtY9q1Jvt2//3CBHdVVWZEZmZEVVVVttt2tjSA"
        "AAAAAAAAAAAAUABQAAAAA5L45L45T45T5Fj5Fj49f49f49T49T5H5H45X45X41b41b4xP4xP4/4/"
        "49X49X49n49n45v45v5Br5Br5FX5FX49j49j5Br5Br45j45j6Z3GuZ3GuXDmXDmhpOhpNrsNdhqW"
        "pEwomFlJspNStK1ZFZJ2J2NxNxGamamuWuWOmOhNWJq2NmNingVatYTzjYTziPWoPWpyCbyCbGY4"
        "zGrKs2g20GnrQ9aP6/rqzqwWgWiRKRLijijSrSoPoPt5LvJcL0L0IRxevZ2GIZ2GIgQngQnsNfsN"
        "fUlqktXFccEngk9VbqrVoWiIGIFMxMwuQuQSASBUBUBDVDUM7hne2i2gKGw5c1Tr11Tr1rV1rV12"
        "so2so5CrIVK4rixlWMsQMiBiwrDKrKqrqrqZYZY0C0DEPEPkTkSRcCLhTtTsv7jYMOmzi+mzixoX"
        "RoXe15O15Olh0sEgSA0XGi7pIdJBVVVCmCmJ3J3IGIGnmnmBGBG2p2p8+Pnx5Y5Ya/Ft28TAwETA"
        "wD777777cD7cD7nvc962LY973ve172veta1u7u7u7u7s7s7u7u7u7u7w7w7ve973u7u7rY23z5/f"
        "39/f3999999999999973ve9bFse973ve973vWxbHd3d3d3d3d3d3d3d3d3d3d3d3ve973d3d1sbb"
        "58/v7+/v7+++++++++++++973veti2Pe973ve973rYtju7u7u7u7u7u7u7u7u7u7u7u73ve97u7u"
        "62Nt8+f39/f39/ffffffffffffe973vWxbHve973ve971sWx3d3d3d3d3d3d3d3d3d3d3d3d73ve"
        "93d3dbG2+fP7+/v7+/vvvvvvvvvvvvve973rYtj3ve973ve962LY7u7u7u7u7u7u7u7u7u7u7u7u"
        "973ve7u7utjbfPn9/f39/f3333333333333ve971sWx73ve973ve9bFsd3d3d3d3d3d3d3d3d3d3"
        "d3d3e973vd3d3Wxtvnz+/v7+/v77777777777773ve962LY973ve973veti2O7u7u7u7u7u7u7u7"
        "u7u7u7u7ve973u7u7rY23z4="),
    "mp2_table_d": (
        "//1IBFUzbSJSJIJJJJ+qqq/r6pE5E40088444445E5E5M089Q5Q4008973ve9bFsWxbHz5rXz5rW"
        "ta1rWta973veti2LYtj581r581rWta1rWtdOjp0WxbEkSRy5a0YMCElrWs1sIAakDUuc50wTAbNp"
        "TWrOcQQghc4hDROaJzAMBwXBkyWtt24QIpSUqVGM1KmpS7rusqynz8IMGFrEtZjGte8UGCgxSVJb"
        "Fsblyc37+tXpSc9rTnMtplsta10TRLRo51iw1rb3a1rXOU5ynOL8v4FgU2bIR8+Yxr3sY1rWtutt"
        "1wtCycpy+fQg+fMZmUnOWs51ZurN0RRFfF8r14xcOGtUIRCNaQhaYLTC1rWX5f2bLnPXqlNve95S"
        "UoAA//1IBFUzbSJaJIJJJJqq+qqqqo45BA89A1A04444448448844880Gmg2YJgNQ1EyYIVTauc1"
        "rVKtYIbMnZk29b2EIQhw1KN1WxjWta1KXOe4L3BbFsU5TmrVvep+EIJa1zmMUqL2xe0ex7YFgUSJ"
        "rS/PxirWiEITOWUeyj17Xt0nSfPoQTqUAB2trUpSEhKEJQhmGRvG+HDnNw3lrAvdrWtjGiI0RGGI"
        "Yq2rRgxrZNpNaS1oQMZziP6R/UFQUchyHj3OWF7azYQa0hAhS5qXNh+H29b1KlYyVN7Wtc5rVKa3"
        "pl9MsyTJrCsEyZSlsfVqStSEEJKbNnZsweB5xXFfPrWg+vWrpzQha2MHuY9zbRtJmmZIka10brWw"
        "UrGGta0A//1IBFUzbSJaJIJJJJqqqqpqqo448844440045BA8044448845bnLc5EURjqOo8drXPh"
        "3vcY2tABrWWiy0ZwnBWFYhw9aMhI1plKtalGtnmM8xRxHJrmt+/a1fod7iCFrYQzlT5KfI0zTMgy"
        "IMFrTRSYw2c0pa1zpZvLN3Pc+WZZgQLWWl6lNmtWtrSEgTsCdQhCF3Xe3bYxWnL3tISEIQSnsXdi"
        "5EURbRtIcNa5f4FKqEKUa21rojdEa/r9qWpt22tN1XnLXOa1rSEMOxh2P8/4iiLjxa2BK052YxrY"
        "Qc7ilcUoyjKcdx9eu91bdDHC1mtUqc7UXai1zXNCkKcuWtSV+lLbWKVzs5e2b2zMcx2panr1zmve"
        "TnMc694xa0AA//1IBFUzbSJSJIJJJJqqqvWWqU88444400444849E1E0440404445A1A2lmUsxal"
        "qWFYatWc3LmtWiEENKJSeODxxAsCkGQcSIxgYMISmta178YWva17W5biCIKHDWuDBe+sIPe5xz0v"
        "6l/Ow7CSJIrVsYrVznaEGta1jJrpNdI7jtfl+7doQSJGMtazWwg1tXVq6q6Louy7PXrWpUpCEta1"
        "mtKVMRJiJI0jg6Dn79rbdtrUXvnKla0iqkVVMEwHcdyRIUr9+51YQa21rWa6LXRSNI1sWx69a3Bg"
        "a20IRiADW3Wu61m4bi2ragQVrr1sY1rWtEK95ZZLLG8bxh2HcuWtGDIxa1s5xi1qY1TGqNo3AUBQ"
        "4dahQrWoIQhEpa0A//1IBFUzbSJSJIJJJJpaqq+qq9BA848488880089E5E488844448w8wtdlrt"
        "cVxR1HUyYhN++EGTnWoAOdJ+pP00jSKgqCRI5ylSMas5OcITnLFhYsX5fnHcfnzIR+/hDJCZyxhz"
        "obhDcFcV0VxW3bzmWLJS0pWtc4ISkcUjkbRs9z3UqVKTJq1ShE5tbCHX26+0BwGty3PnylJ08YqI"
        "RjCEhCO2R2xbluUFQYkQY7FhSita1pCNbJtpNsti2IQhHHjSkqVWoxja1Sq1XiS8SDEMXPc9Uqa2"
        "DBEJtrAAQj36g/UHpIkiQJBSpWtDhnPAQnOWshHVE6ol0XREkShQoQfv2tKxjW2sxkl0kuj1vXJs"
        "mqVKlJUrWpIS1jna0AAA//1IBFUzbSJSJIJJJJqqqqWoKo00008889BA45A1A00445E45E44446M"
        "Wxi00zTaVpdmylLlwpQucYy1sY1cGrguq6tY1g4c1tq0xjVKSkIQhhKsJVWRZIkiS3bSmxYe9pz0"
        "o1tarhhcMK0rSQpDZslKpU3uTWiElK95LhJcHPc9znOq1WMr161GpV75yxklsktixrGQZBvXtapk"
        "ylNnMQmtWtb6rfVbVtgaBhYtrXLljHQhGLW2tdjbsakSRLYtnr01q9e954QGNStakmckzRlGSBIE"
        "YMUp+/hCMpNa1oxuOxx2QbBssSxjxtapUkIy1lKCFjApsFNhwHBoGgPn0IevWta1rW5yxj4PfB7I"
        "sisyzOnTGUaJCTABzpSa0AAA//1IBFUzbSJaJIJJJJqq+qqqqo4444440808004488488880045T"
        "pqdMgiCT5Pq9dzlufta+1mtc6EHzs+dmRZFLEsdOmtNVMxlmtCFrWMolVEqWFYYYhhSpa1I1IxkO"
        "drVKc6aaTTQxDEcZxho0IQwIudhrQhtZrU1imsTBMGYJgo0SERx8xjVKpRjGtxGWIySFIS4LhcuU"
        "obxbGRc4QiljF8lvktfF8R1HUaOUmzcOcQISEhBrVratbYGgZGUZTpyEQlAxgJSUq1mtjA8YHR1H"
        "VlWUaNa1nJ1rNUqMbWCGEbQjZ/H8RpGrNljGsdBDac3Oc5SlBmoM22bZa1rkyc5WJwxhyEhC1nvT"
        "KCZQWxbA4DiLFtZJVTnMIRjGMOcA//1IBFUzbSJSJIJJJJqqqlCqqo888844444484841A01A084"
        "4440046ckzkldF0U5Tnz5rWLHGMRi1trOdeELwgZJk2LYqJFay9fCFUpYxrb3UESgifZ9m9b2vXI"
        "SFCxiZCNbazWvmx82JKkqDoPXroRSpHO1rXvc7OXLk5cqwrADQNSpVrQoUpw5xjNa1pJXJK7fN8t"
        "K0164hdOk5qa21iEGNMVpitk2TRJEkqWcz5/WnNaQlKWsuLFxYQBAJclwcPCCRJCBCEnMpWtcZjj"
        "MDkOUuS6vXe9Gja07W2tKTGNWBqwI0jTet7XrqVXr3u+1mMa05ylaUrVhWFY1jSpTnGDFKI1tata"
        "1tIypGSNo2X5fjRrW4cLGRIRzlrYwAAA//1IBFUzbSJSRIJJJJr6qqWqqo000404888844888484"
        "488444488p3lO+sKwhiGHDgAKFBypVKNbGKlMZJjJN63rdt3WrHPbt3Gtc5rWtYzc57nNHkeb1vU"
        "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"),
    "mp2_lsf_64k_22050": (
        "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"
        "5r5r5rWta1rQ"),
    "mp2_lsf_mono": (
        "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"),
    "joint_noise": (
        "//2AQDUzM0MzMzMmSSUSAUSuq/HqLqjqruu6s7ONQLRNRNVRQMVSORNUSPMUMWRPMTQMUNTMZWTP"
        "LVNVOVSMUPMXMYUNZVMXMaUQNQaWMZWd3fffd3d3d3d3Wxttttttttttvm21rWtfNa1rXd3333eH"
        "d3d3d1sbbbbbbbbbbb5tta1rXzWta11l6B98125lZndG0JHXC2282IoRah5wnZURrWtyJmXLdttZ"
        "TeR7QeQMIZZRUpTOcwW20QMqwNYjsiBkF2V5aXhlY1rZcRtTjaTjDVxOWaRsIVnMm0UklQmD7MBn"
        "djNvK1G1E281MWmkmkLuapRMVmjWknaqVnpSimnKq6JRgvBJJy1pYHhA9W1eWc1zZR6bqkSRWjmm"
        "Z2AUyc2CiTUtiIoOttG0VL22jJSU2OWGpCaDyGhbIpCJEInCZVW3ThYEY9LZ2VukpldvmzRjWXhU"
        "NMw1OCZKpKApq2axkSRNnaFVoMYUZ4SpG4EHl2ADbTTqSbybU0OZtjJTVTSwM2GkJ2yVxFRnxhYa"
        "Cm45Sio5nC6sTMGvLFcWzSsA//2AQDUzMzNDIyMkUiUSCFSK+qqq66qioraiqqYw0o0xBA1NA5Ex"
        "M1Q5M1I05M1NQ1Q1Q1VE8xU1Q1A1Q1hU4xU1U1E1UxYxY1c4tZXT1h0zOI0R6KBhtsvUkpTrNpcn"
        "zTF1QWC2smGsEc0kFRKKkcyxbdZa7JRumnNsOCJiRbjjy5bWyzSllj4bZhKo6eHInELuldsjG5Wp"
        "Leo2xQSJemGxcvMVrLsnY3IiNmOI22U8EsNiJNgfgsNsHCAWOuZvmpayKapnd7DLahAM+Y29JxlT"
        "lcMtN8l7IZdMvbhizS+AyGjIpIaCgbTxEFJgzy05+1TqLYNCRnfq6CJBpmEqAklyRzqpbYDMs2Fy"
        "wyqEfEBwq0bS8tcaotxK880OcLUwXFHW29lQnmkmDy7Wss0UglWrXLR817tUdTc5DSSkkh+k65pt"
        "kVy4iDaYbwqcMzSrBQDoyy5onNq5lVLlGyJ0/hcTtUlZZsGqmWvQHlHiae5KWrMkAVJkUUizY0vp"
        "07jZe0oGQsZOJN5NUlQKykywbIwLaf2t5G6r/QN8Wj4hCNw0//2AQERDMjMzMjMmiiSSCRSO6q6q"
        "+6aqsqqqqqo040ow488xIxM1I4tQ1M1NEtNY1dQxQ4tQxU1U1hU5E5UxU1U5YxUtU1UxUtdFKSnB"
        "zJwTaW0VuXIVapUt1DmSIStV5odOy22JOE4DY+LYOrVOuwpttQxNC1RamWzGkOxCazTT1a6B5wgh"
        "+ErKtcGAOOhOFSIOainDpifiZFvat7Ec2M44sKHDHIrdzRVWZybOtgLGLF9d0uVObaIRhY2tITmi"
        "djLRu6NZmRlKvKGP5CW7ORrmrgHU7RQqpqK01asacqS6RLSJyRttvDA7KnxmIhr1LqThrdbdGzpq"
        "751RyKEppCRSJqxtFiEZsjYEivbdiyBW1ka471KTPbJSZBNNpTRSTaxImnSyaprFSN0Iqop0437V"
        "1GG7UcpKUpTJOBlpU2m46bSNrjIp0WOOSj2apQpJK8PKqptvUxMJWSHFbojbGWZFc1sWwaCN3QjN"
        "sturC+iJOPVwyOWIo9SnsjhqQFS1dnIGJ3luk64wGbo+KFqRhs2JsQ1G4kj0asrIG50Uqa8A//2A"
        "QDQzMkQzMiIUUiSiSVSuqqqaqqqKqqqqqbq+MKOLQNSNRNSNTMVSNUOUMSNVOVOUXUMUNUNWMVOV"
        "MUNVNUOXUOUWNUMVWMOWfVfXDGiwrjZaCB/YYjmVeSP1K4OcTGGQGmRcKht1va8raOqWRacBNkm0"
        "YkRvu65QOvTlEgNA6ZWqdX3W7dvJMLRTXpJG5KK29GIE62r7qnx80Y8bHqx4zXJ1T6jxT1geCWKl"
        "Mrhf3BuINzhDttta6dWhdYtjbOMBsLOZdxJJXXCnrFN3cGPa9RNhssXU9Ud0pjSpEE0JJSrxc0a3"
        "dJXVvWK7HF0GkgEsprjpV11iz8x4qFbSNZY7JE5JLpXW+W3GgiBfOMWDSAlRvmsRTrswoiLiGGgH"
        "RFFeamiFPgw3Q6QGEMUQaYpaDzDw7sqik1dEVHGzvanpPhDT4oJTWg2BIMSYk56PSjRrrmgVrdsW"
        "iIpuK0v55hZss6tIFTVEJ5jN8mhs6VSbbUgZGzjDXeQM6zvqLhrfUYBzRHpko57SlNJyqbIpfalS"
        "HGGTPl1S13w4LDUy457N//2AQDU0M0QzMjMkUkSiAFSpq+7qoq+qrqrq6qOLMQOMSNRSMNTPMUPM"
        "TNUOUMQNTOVPMXUNUNVMVPLVMVNVPLWNWLOWMWLWiWddgd40CtIarRYOilFli0UFqMm1neWutXBa"
        "oLVbImH2ObDfaVCKQTeQJC5KCa42WmmcvnLhpSLM1ih19yaWKKwqv0tYe8VEsKchxEUUs7j5U1bx"
        "rSDu2hLZW3ZWqozEqVLbE3NJZKKbVNE6QvTtILvbUFmJJJEgzta007xGEGtt65t8ilIzfZhr4Bxp"
        "bpu2XWOe53dDD6ps0D0uRKjkpfNuYcOCVb5Aw6MlmsvIyorNH0wzy1asmtY4S0o3gpzN9HFE/fZs"
        "+fImUXo344W3qlklUGM8L3LGNN9JclWfMBM4BGK0ruyRqaR+leDYrDTaRMQCOYbi9VOEK2pe8l+R"
        "dW5IsGaWaW5ne+yQyw7ipGEnTG3N0unRCtfSPlo7sIA6h6bfle60U2JKTDC7Kp0RCStnnEwzg0Fb"
        "AvSWIwwfnql0bzHo9LSOPDcrlax5Q2O+ejQsQ5BMBorD//2AQDQzIjMzMyM2iiUSSVCrqqIqoaqq"
        "qqqqqqrjCzkjzUjUjEzEDU0DD0zEzFTEDVEzVTFDEzVTFC1TVDVDVTFDFDFDFjFjzF4ZIyiWJoy3"
        "LVk2yplIpW4rcQeTxC844Z1WuhmrVmW3outOknYpXYVGhSDW0NadLcyEiDOncyOfoJliK8vLqrLq"
        "onEUSmixXUZWbZSdVhLmo4ijhsV7bWc3isdF7AzFGFDEpHUiwMFSDidUM1q0JqtUE2IRpwpTOiuk"
        "kZEGmhlIU0ZprsWTYoiplbDGnU1rYubYvEu4PKVkalLKxbc4FqEQjlaayUp5ZDNc0jqdNdzE7EYH"
        "G4o5laSkpEYbmLaZcUSxo9ZGrzCMeWcerjpIrHY3JDLNqYUm0axiRmdpbpquw2tvbTXdKWrvPpSY"
        "6wm3Zq1oTCVwbLjqUC9sZWmqoY2NZd1Kc1vNKE6U20xBK1oqnxrigUqWawT9gYUiFVIlXOc/Iemo"
        "jTXAiqnTY1FcQkiid6AVVeLXJa4CmR0tjLIkRG1ItGla3pYKEUbrYzr98VynUFwJWyAA//2AQEMz"
        "M0MzMjMkkiUSCVCmqqqrsqr6oqmqiqow40xA1AxI1I1M1I1ZMxNY4s9QxQxVExdQxUxU8s9YxU1d"
        "QxU1U9ZlQ1Q1YxeCl3U3zwUw9iSNuJIZqyl1cyREOSMk5FiWZbsW1MT1FQigT0bu1GDClZXEkfTY"
        "ccpbCo5MB605tdCj4xDS2OMRJyuzO0843GwrMWYmxg3BSyAFTaRm1cO0BQklFzjPKrcS5mlTUrbz"
        "joJxCBs1vAhBuS2SZLSscWatrPUN6TUq1Cm+cbdrpXxmUxcJzdHTKTHmymsCJKkSsJQk4W2oJNYj"
        "a9FYb9DC8NRcvXFmFKR1dVDtcM6pIC044nFmaCyfEa9c24xJjXtkFEpKro0LF6y5Lro4HjLo1cgL"
        "aOjIFdIqnlrrShma8NL1TtUK03Ctq0lTpWGaR1TIpmZxWuDUjbLud9oU4LZxVTayzuPCkRSm0uka"
        "kVtX8WqxIxhLVkOVES9RAPjytI8zm6nM8GnqqSyQm0lWIJxJqnEymbHy026qyYpq7KyxCzKHWfaA"
        "ENxLSu5BLsgSsS0A//2AQDMzM0Q0MzImkyUSAVSqqqqrqqbaqqbuqqo0w9E1Iw85IxMtM1FI5Q1M"
        "xQ0tQw9ZM1Y1QxU1Y0xQ49U8xU1Y1Y1UxUkO0IGyImKgIlY1tDYtyNNtZ51lU1MRVQfaJBBXNbtD"
        "xW0zoi0bLmjrdsJNsgyvvdohJwpAqYzJNZg8dqlo2GOqZGZNYFdqyOFSIyH2ZcRynnOeJLC4WStS"
        "r286iUNQzL8sWkb4hZpp0bijVyHoNti0L1arVaHiW2bTFRGxfVtka3MtNKNPZkkqC9VOCkOGEE6c"
        "3bHOtDOMYzGYja1ldhw4ZL+bl+VQG2adlmnC4wm6lkVZea2YYkkTOrNyMFtOQ7QS0U2UmSpfador"
        "DtNRsyjudagUpNLrYqI1EpwX5diPi3CtoNWsax1iDVUaLNFjURK1styPxMxtpxX0R+bCGvtFarKh"
        "nik7YccdwyvSI4x7bdZLMNMjaMSpEW665+6Rve64MDHUqpnEm9NY0ckiNMuZgyIMjYGXMWzOXZog"
        "XPkmuMWAIGUzWI0uwiXcRKIs0ocbF2ki1zlRmRcQ//2AQDQzMzRDMjImUiUiCVCqqpqKiqmqquqq"
        "muswsw81A5ExNI1I1dVI1Q5RdQxQxQ5JY1U1Q5U1U8xUxUxUxY1ZU1Y05UxRekiD5m7vWutJLuyX"
        "kPSZzTCx8rTFpuE0+7kkW2rELOcXZIrHuItobAj7B1ScpXMcM4KvVqMHm6xGjdESJtU7u0M2Myec"
        "iHmQwUDiQH8SyAlRE+6HZZnOkucqAm5QXiFKNKtGqkJaANOCdWYxcXy5fJYFpWZysey5TXOpEMlB"
        "kW63IOkQpDtyBLR7MkPLpy9qtTzpJ4gWNWZ1r0QolKnEsaG8Yol1302vOpG1mt2QZDw8pMMVs6FA"
        "vxcZZT9yPhvLgpC8Tkrtq2zs0Yc7rmImpeBV5BAL1oI3C80mXZalucRkRzB7YFGZmkbNby0A7upq"
        "QVGHAZjiCqpQGa8+th71gWI5TjHcqFlkaVSmiFtqD8NjVHSPybZIvfChrfQsW0lgCINB1DuTqjzF"
        "W7YdIxQYlGnaV3aI2nTTXTbk6q5EOZ5FiSahXqsIIOxA5RhKWFmkvXBUOHVjotUA//2AQEMzMkRE"
        "MzMmkiiyQFCqarq/mqKqqiqqqqNMOPMLSMSMYRMUNVSPMRUMUSNUNUQPMUNUNUNUOVPLOVOVLVNW"
        "MVNWMWaxJw6k9y6ytbLlgYYehxJAaOoHRYrmPNwgMJbJE7JSCtnZ0SeejnL0oySJYORtQkVWRP6r"
        "xWJJDcjlKSICZcWyxEtS2GIDSONqGxtjvC4j7eq0QskfhlHPdUh4unl3ZaOrfDBop03QtvRHBRaP"
        "1UmMKbXPay0Q0BRstw0LmCJETWyJJu0WMdk6Y6st84N2xAjkGaEiaWTiZthuI0riKxltFmqW4SlC"
        "1bpGqE6YT0txkiyz5iTTTgdGkWc5i5iB6t65LD3lB+1lqs8c2OFWBkNWqWQbaqnK7wMuRCGt11dH"
        "bPK8btSzoKplJstXJxisaSbxxE1keN2rRsNSovkXW4805tk1z68VFR6PSlbjyquIuC7KyhyOVvS1"
        "Y5ORGmJFqivNWkXcJkLNxsbgWVpXW2q1uoow4yLUNAyjq5hW1b8MlXR3N5lpbsHPqEEdZyxvNN32"
        "nmuR9dtOBo3T//2AQENDM0RDMyIWkiUiQESmou67qquuuqmsu6NMPLPMQMQNRQNRPMTMWSOSTNUN"
        "TNUMTWNTPLTMUWNVMVNWUMVMPXWTMVWMYVLWXOEsKk3OHh4iJf1fUtMEVcDgaSTU01giaXtrWCjG"
        "LqrkKdnhndoCddTNLoTpTSi1vHOtkLAmxsCtZWyG7e7ma6mp4aFx4wKYbdLtTVkRpFp7SwaOS2Y1"
        "LGzo0jHaXx1cQcaNYQhZPXsspKq/AuXGoMGwdhTrKJGxJyFTCc9a6vYZlJGxKqp/NVk7oGElYtal"
        "z2yMLh1h2VHSg0XLiUKUJ9q1N4H3qow0zV2KdGaGsDSd6h3anoMTEuDSgcvHtmJvX7e2K7xNrtke"
        "Kk7Rq2HdUeBsqD1lbcjST2YdPZUgxbVM0dgw05BCgmQl8SraGaEwBzTJMSzT01KUJ1y1LSBmVunG"
        "Roz3JhVWkmbXVvERqaxydJBgt0T75p17QUk2nRzK8HOqGlmR6jJ2LHEca1z+kmgXK6RsKLeywwXE"
        "bu0JydXaRhmXaX0UhdW1jqy1trxYd0LSsZBQ//2AQEQzM0MzMzIkUiUiQFSqqq6raqKqqiqqqqow"
        "s481AxI1Ew9M1Q5NU41M1QtQ9I5Q1QxU1U5U1AxU1Y1U1UxY1Y1cxZoFylRn5nKGa6dLEo3o7ElK"
        "0V/aZejAVOvgKybSNdKMNC8u+RtM8jqG20ozQ5pLbSBlVq7yVGs7tw1z0bpOeZHt1uIpAC6lgnGJ"
        "osNYiihG7cWldZOxGUix739JHkKTTOrXhZDkmYi2U0oj4BuoWrFC43nbzkLrl8VoU1p2lqUIo43L"
        "kW7ksBUNLckG01qwTQqo7FJbFUjPEybq7M03NYzNGCyccGPZxsnUBLMhaLkwldlVbhKaXdEKapE5"
        "FNA2deuInqkY9c7ctrQthPDnbEO1w0nUJo4xY8pngKq5fKgpio2yCiiOVRKIVo05lJlqqKdYo26y"
        "09XTFHGredzrg0QlYwoIJmdc42tjMPCMduO0ooYikDasbg1mzUhFVLDXNxCBqNo/TJRmbRihb0Y2"
        "HTJQU21V12SnFcEVEbXNXoU5DRGLEsU1o5N67GoA1oiXE8FKWKn5GcOFrZk0//2AQDUzMkNEIyIW"
        "kiUiCVCWqiauqqKqqiuquqk00lA1A5ExI1A1A0tIxQ8xM5Q1M1VA4tQxQ1Q1Q1Us8xY1hMxYtU1l"
        "U1UxY1ZVIlKSgGssqx1OOOGxvW02JVtVrIibUtCB8rmkUXHbBpaZY3W4StqQ4HIhWEW7gxuKXpDZ"
        "W3BY64apVXL3Dit2l3pxt+U2RU/Ci6TmRsuJXDbvCCQJrGifbDm5iai4RvLDUkdBXWY3zy1jfWE8"
        "znhB3CVB4T2nNqFavntyrIkWQkO43H5t0ViQ5M7yYaW5bN1XCt3o1GoJN1wyXGOSi42x+BLWpRlL"
        "BSOBlLzFCaqWOao2uicuJM4YFoSBHKcNSLDw4DJyLDYqHByjN+mIlmu4iGJK5iEURbXlaDNsfuqZ"
        "FA0zHWbR5eOmpVxGSHZVECXUtRt4JHDlRByW4CivlAyFcxGGiuSodh5meSTialpX2DI9h1TipwIj"
        "WG3tUOg2nrLnB62pgpyut9XEuR9Y2V82+jWwNS8oeCnuPmUjC3CIhJwXiMroU6zWSFItTlysjxaM"
        "Yzkq7zg0//2AQDYzM0QzQjMmUiSiQRCKu6KqaqqqqqoqqqMINKNQNQTMVRNSNQNSORMVNMUMVNUL"
        "TNUMUMVLUNUNUPMQVMVMUOVMXhqsWa9wdGmIkOsm1M4q0u1wOTauwW8I9prutZbDw1+9dbU2VauG"
        "YNWNo4japfpQJtGmRVcbASaGgniUv88Vsl1iOku7imIdM2L8GFmbs08PMdmNiQWxjut/FRXEhFhw"
        "WYgYeWrYnWiVuAQ4A3kBU2UjAJqVI5+ZS0q29U2TRgLUlDQCyW62HnnC21ddGcu0UMMtaxDs4N4e"
        "UOwby0zZbU0vZOScGkcZchZuG9pYaL1xo3U6WzUbbrTwbEgnA4t1LTe223EpAkfJYlcHXS5velat"
        "ZrmxQwuTcLIGfVqEoo5KvObQb5VYNlmr2+VLNTJxj6RdOapMyYsASRqYjk24SnQZNJqcuWWtjmDJ"
        "lkpdGRSBY1CUkVKVo0qzN3EUqFc7IPoLrV61PFLBJE5Y9GWIQ81T+NCS3kFpIjGoOQU1D3TB5Ghl"
        "bMlYSEWNJI24y/nqyNEFFRJQctqyzbQA//2AQDQzMjMzMjMmUiUiSVCqqqqr6uqqq6qqqqqjTDkD"
        "UT0TEzEzEjVUjzEzE0DVDVDVTVTlTWVTVTVDVDFS1jFTFjFTVre6WQRQaUzrWsTW4jYkrXbMiGR1"
        "OhINlWGwrCWWyqu+pdUhqmCU5EkZSi2aTILdpZSUEHvcKxXe0k4yZ4dLHjvVI4i5G421QolJTLDS"
        "EL23lkPAx7k5pyw18nelplpU2Soo4A3GyQjbColtQ0ZscqmpKlpKeWtjl8S1cY1Yi1Wo4m1YwZdS"
        "uZap69EQirT7Pg8qmEp2Kh8Ji1KFUzDHJERTRcm1wc4bauVGrCpR1JKW7y09xFM8aJdBVFsk/jcU"
        "cpsPcMtoeaBrxjC6nGHOBdenS0pE3FHVI2FKiWSuOKI412BwnQuGDnmIU7ktQ7bPGyFpIW2a66TR"
        "ciypnLixXrLGwpKtjtpuFeErZazKklE1I4g6TcqatmQo5s3GqpqyI8zhsqTJMGEam5LG5U2oxnXY"
        "FjjwtKZ2W3ZzdsCMU1Lq9XkjXXfbKS40XqsiJBjgKOnQGQXweMHwjAIw//2AQEQzM0MzQjImkiUS"
        "AVSqqqq6qquqqq6q6qo0o1A1AxExI1MxFM1Q1MxU1MxNU1Q1M1U1U5Q4tU5c5Uw5U1U1YxVreTfJ"
        "nlYajqGkeYFa22kzUoOUTxjwVJLqhsSwbIwTmcSSlhiSVFYXbhx0lYPwGvrtyFic2a+y5rRwbRUF"
        "tkzwrRnpWW5NzFVI08RL6Y2i0NCCKItkryw1mtcplkZWEaXlYUlcaYjTqSP6UUf0lih7tVLKbd2q"
        "xBXpooWeZhpfbSacLnRBmsGMnE5pwiTi5rW0RV6lvd4h+iZpriCSttUuPBUgd81WblW2aTCmatJ9"
        "4rSOWtkJItpVfaok64y1gtpVQCmivIbIUPcZibymYgSmrZrUWU3KjZCuhsWC40fNS7xUCy+wSLm1"
        "lCiVtvWJRjKRTMFtMRzFM1TV1i2W9wm1yQMavaQpVna04mmidR5hdK6lrMv4hPQ5RdCQ4VVPoXWV"
        "R9RguFXF7haQLV2rUeiZauV3E/pVxM+I5G9hZpGOO6UnLh5fAdllneBqOaMRDYLayvlTUgsy8Ca3"
        "stcA//2AQDRDMkRDMzMUkkUkQRCmKqqoqqqqpqquoqMNOLRPLPSMSORMTNSNURUMUMUNUNTMTNUO"
        "VNMUOVNVNVMOVMVPLOUNXxYjIsBVSMebCq6moY0kaKZQaCUedQ3tMzOS8qKnKriheUINnSjtR+GY"
        "LQagLadKDXU0LT4vmhVSjuw4I4NDTYoWpTcvmQarcUTzTicQ4NCNWJVxMkI2kPSzh1e+XzVECX6F"
        "iFaQcsqxIii795RUxNKH1tGU3cmNkaSjVpqUKN7LjgyRusjjOm4CycYrV/FoEdVMFzvqbLI3DaMB"
        "CJoTjrdQVdWFfCjT7K4JaRIO13dFk6mdnV2RcPQwcMLJSDyUzj2rJnr+EOsVjYkU8sOlaZqTPGZX"
        "RLEKLTuTabiSno4TUxJekhIbNhjmtsGQgrZAJjjh61sUjzLcbmYMc93NJmO7DsByrMM5fxxU5wSy"
        "W4ZqyadSbqsiQuetxDSG1Jz7YViYhKtFOVYgbZQ3WU3qkatEETUZWfRF+G7V3ZYOUWeYylBuRdux"
        "SS2BnwZzIlRxLmjUBne6uEkSI26A//2AQDUzMzMzMzImWiSiAVSuuqqqqqmqqqqmqpo4o4s81NAx"
        "E1M5M1IxMxQ1UxQxVMxU1Q5U1UtU5UxU41YxQ1Y1hY1ba616oEdWOWImZNmIoYWIlJSuH8xJGljh"
        "vmQiSrGhcutpY9dmTX3IS3I7FtW2inThOSFUwqK5ktuRFcp0voGchVV8PlTZkYSyiULTll8VRNOO"
        "pYUEHFbZ0m3KLJiJRZYdZtRCLZsivRrJI6UQ7l7GuQ3gGJIjqMKgZ0OIpnWC2mDIjEVIi2kSIJ1U"
        "6zgZ+G7aBRqtukhlOKd7RpZ0chrBFQTISAWgBunqQsopYEtmAKeJ2YpWdjWFdyFQVxyiR1oqgyOZ"
        "bO6glekU1VkOIaaFR2VYdHA2m1FDUi4nG083OJjoQsadNPDKviFmqih6RJp2kiyLrkcQecbkieiQ"
        "WRgSy67rVDhlUeV146mFl1ysVVpM3JM5SNtpqdatLnqWu6jPCEeVm4KXdmhpSmlVGZG2GJaI2G5i"
        "Q2gUTCcQ8hs3KaMirpQzVzlndoYTkFLkRdKlYSbns5lIxrNcMGas//2AQEQzIkRDMzMkUiUiCVDq"
        "ruqqoq6uqmrqaqos441A9Es1JA1M5I1MtMtUw8xQ1I8xQ5VA1U1UtU4xUxUw9U1Y0xUxYxUxaA39"
        "3JaWGhSIxc2tsFtRINsNldnbczDLK75jWlcxt3MMMTTtMy23kvjG2ZQo21HkBy2A8rWuRBrqNpSc"
        "6xjYqosaSS5HV0ebKLjbUhq3ZrZVB05ZYtoQgSrJQjLdyoyAuw41NwQiuOOyxrHsjwfDUts0jWww"
        "V8OnVZczXXOIJB6q5GcW5G3fqepclRlLHgN2wqeplokRLcpUQQxXgeDTiTFqcN2tBELpX8Bjs1Em"
        "qOXER1OsZptUTXZAtVMxEU2cTKzkAmjy0qtJkIxta0NiqSGiNyJufNk4tEjWqwtl+rCLgYoNkLee"
        "RItmqY0saKIhAZdjQjbiQTaV7BIIzEq9e3K2wc90ILdE1EoiNYw8lZJpluuIMKsZMmKh2pJNdNjz"
        "bhWcQqZaVVWSWJa7ItkpIGZcqTU8GhHI2tyhs2QmscRcdGVVkspSDqKjWUcauoIJXcc5ojTprakA"
        "//2AQDMyMkFCIiISSSUSCUAAgAAAAAAAQBIAAALP/Ma/OW/RY/PSZ/MQ/Ve/OU/SY/NS/Ub/OX/W"
        "c/OX/UX/Pi/UY/OT/VZ/NT/Uc/PW/UY/OR/UY/OU/VZ/O/Vd/NS/Ua/NQ/W/LR/XPU/Va/NQ/Te/"
        "MU/Ua/NW/Ub/MW/Xc/mUFoqAL1YjkcZIgAZ1uvNZAqkqiMlJ8IRM11vCyvYhOIYRQrCQ6Gr3sVMG"
        "LfqS21mKqhzgsi6LmTta1du5EPr2Vks9r8CHYkqi6pESpjWMWcmTcMw8dQKrKVtSN4eXLbbogBaB"
        "jZjLbNF0q+8MtG8WKmRc50CDHMi7u7uzu23d22tjVsfPnz581rWta181rWtd3d3d3bbu7bWxq2Pn"
        "z58+a1rWta+a1rWu7u7u7tt3dtrY1bHz58+fNa1rWtfNa1rXd3d3d227u21satj58+fPmta1rWvm"
        "ta1ru7u7u7bd3ba2NWx8+fPnzWta1rXzWta13d3d3dtu7ttbGrY+fPnz5rWta1r5rWta7u7u7u23"
        "d22tjVsfPnz581rWta181rWt"),
    "mp2_crc_joint": (
        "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"
        "7u7u22221sWxbHzbbbXz5rQA"),
    "mp3_shine": (
        "SUQzBAAAAAAAI1RTU0UAAAAPAAADTGF2ZjYzLjE2LjEwMAAAAAAAAAAAAAAA//uQxAAAAAAAAAAA"
        "AAAAAAAAAAAASW5mbwAAAA8AAAAUAAAiSQAYGBgYJCQkJCQwMDAwMDw8PDw8SUlJSUlVVVVVVWFh"
        "YWFhbW1tbW15eXl5eYaGhoaGkpKSkpKenp6enqqqqqqqtra2trbDw8PDw8/Pz8/P29vb29vn5+fn"
        "5/Pz8/Pz//////8AAAAATGF2YzYzLjI0AAAAAAAAAAAAAAAAAAXvAAAAAAAAIknO9Vy1AAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"
        "AAAAAAAA//uSxAAA2uTZIg7l64LXmeQB7L1wMnyrMsSrMsTDMux7MTTDNqZlOgX5NNy/MnxxMWgq"
        "MDAFMKQnN1844zdVMsFi6tgBBMMMwwUAbzugkIgERQTrgeIMMVIqRiEOXXYawzhyJZdhty3fOhkq"
        "xp9D1Gz7hq9Xq9/uAwKxnf7gPGB48ph48ePKZhv3jymYb9+/v7v37+/pR/Hv6UeRKDgQBB4OAhB8"
        "H1A+D6w2D6wwCCwwCCjgIKPg+o+D63g+twILggqGFQ+qHy8+XsXcUuKatOT+j/P/////////////"
        "//////////////////+MAEmBQB2YLQTphtB2mIkP6aQjUJqghwGBmB8FQSTA7AmMCcDoDArnuMjU"
        "XlMY0zjzMNLRM2ZChJLYl4UwXVkjWVSqlYjDtA4TDl3OTLbkNOU5TvS7N8nkOUTNt6rUNVz7cFhV"
        "qte1y9YXr3Vnz5691h8+fPreE+fPrer19Gt6wXr2vzWCCp4GQVcDQNQaBqCwNQVBWHQVUGQVUeBq"
        "eBpcGrwVWwFSs6qDSoaXPZ3q1Xf7+S93F//7ksQAAdk+CQQPta3LDMOggfa1uTAiwJ4wJADbMDBB"
        "WjBQAp0wuEgENNQ+GjSzR9owpgJNMCLAtjAbAEUwOcCaMEgBQTAwgF0DAKSSIlRBTO2P1dFKXkEK"
        "nU9NiZWymukkibpJulnlL6B4+7vSVP6S1Mtz6k9vSUh3dE0TagZoos9N11KMVV16lLR1qsgmkm61"
        "76t3P1ugfUu67LW5ygtSVbLUq2kkmk56jdRrbSVSakm73dnd1HZg+mmtVNNJ1O+1aStN+tTT6J/d"
        "jkrQ3XY2x7PlP/////////////5gGgAIYESAxmB+AbRg64OaYh8LJG3f1XBtigs8YiSEKmD4Avhg"
        "fQJQYGmCJmBkA7RgPQEgYAmAEqAByx6EuXzTTUpmumSKa0VO10DU4mlQZboKQetTqWo/2Uo/rRap"
        "SCjXZSZubrSTo16K1s91ovSsrZStV3RorTp6d1vZTsgtJtlIKUztZZv+61tWt7mxeaYKTSp7Mkyr"
        "pVM773Tq6Sakk1aFG66bL9epBBl0FH1ua+kpboO1Na6KlpKOq2YEqE4GYI//+5LEAAHapjMED7Wt"
        "yt+zYIH2tbkwIgChMCNA3DAtgWEwTEKqMK6IKzSZ/zE0eYgBMJzCXDAdAMUwHcA2MDsAkTBJwS4w"
        "McBYAwCql0JSUjRB7MtFlOnJjLrSVWo6cKbO1aNBaG2kmgijqMnVexktanN09VF3QTdlI1Xoq1Np"
        "1oKZ0ltUpFJPoKqapNS0TypfpOplUlpqZAxsvpqVQUtTPRWqig6taZynunTWzPdaGy6S1IrQQZ2d"
        "kFpLZjVVnWld6tutOd0WpuzWMegkt0lLspVOprJnV0yJ//////////////////////+CgHcwIwBa"
        "MEDAzTB3gbYxFEVNNw2ooTbiRVsxFgIAMH1BdzA9wSkwMoEWMC/B4zAcwJUwBAAIUDEsHuSBo7NO"
        "rQZ0JW3dPuotTX09FbMpSFmQXacZHVbrQpG6nWpktnQRdSutFnecdbqUkXzFqk0LpWW7Irp3a6ak"
        "E1rPvR6KDaloWs7upbu6TOieRTd3Qd1qdk3c9tQ0KOavv0LMTzRNlYv84B25zyqbS47sctBuSMD3"
        "xv8dKaiX//uSxAAB2dnBBg+1rcL5RqCB9rW5MBzAiDAdAMEwJUE2MD4CXTCQR0Yz07hcM7lHIjB/"
        "gh0wE0C2MBsAHzA0wHIwQID3MCsARQcAjKwidFFNZy1VHSkgmmu/RoFt3booJqQQspFd6lpnrpIN"
        "U+jUyfX69VN69ZstFabVshQrddnUgymZT3a/QTqajtZV2Zb1LRdd1LroGdBab6tO/WyqLuqpG+rW"
        "9I3shdFmXXOqaiD2trKBXFnBlKEBkMoHhUEkmqwb////////////////////////////////////"
        "///////8WAfDAkwFEwQYDAMHnBnTEYBQQ3KWZyNv0FFDEZwe0wfYFwMDyBKjAwwRswLQHqMBqAlj"
        "ADQAlUgl5IEuX2N6ZxC6k5fQupPW5qspIqdpomtTqrpLst7UzytbqqW5s6q1mG5+qjpqXrZd17pX"
        "TOOmkt6z1akFL1Vrq0UGdFS61vs7Mks3b9TJV+fOO6SCaFDQRvZ2UtTpKtd3T9Wu12RqQrrZdl60"
        "0mWyZm61Ku+jWpSNq9FTqoobJJJuznt4Tv/7ksQAAdmqMwYPta3K/0Fggfa1uTAcAIkwG8DCMCMB"
        "OzA6QmYwh4djM5x5MTOChz8wdsIoMA2AwzAdQA4wNYBpMEJA5jAsQD4IARU+hOSWNDRF3UtqdcoO"
        "p119E6bPtrdaFStSkVdZminSW60V5o3WXKd20fo7Job6lLdNb6bpL2fVqRUt3Tma2bUpFSLsil+y"
        "anWu7U7Pra1NS1bszrta/12Utk0EXa9alo2damVbfndqkVL3Sd7pLQO9SSbLtZlztSV1nZeM1///"
        "///////////////////////////////HgIowJYBGMENAszB7AYQxHES5N0KkLzcVxMsxHQHYMH5B"
        "azA7wSswLoEeMCpB8zAYwJkwAoAIUzEsHuSBcL63Y6paakFGz3urTc6bqQbVM1111KQuzZ1PWu6m"
        "00nN2Uz0lrc6pdXqqNLGtk1UTWrUmhqdBbLeyTouyKkE6kU9CtFnZbsg7vTdJdN6NbGi1M1BdSrO"
        "eROVXdCaTas17LQSZJ0KDOmyu2t17IU1e9FS07L2Za01n0brrDlGL2g+5w//+5LEAAHZWcEGD7Wt"
        "ywlGoIH3tbkwG0CKMBqAxTAhQUAwNgJvMH5HfDNiufAzSsdaMG0CNTAHQMwBAfJgboC8YIYBrmBZ"
        "AHIYAlKRE6KKa61VO9SpdU1T12mL69qzieb2Ukhup0D+pb1PpVLSY/RWno63NFu6qnWugcUuulXU"
        "zn1XuzVo9Ouuzq1fe6D2SSWvWhWpEwdSJfWqrV7M+jZbKWnq9lJH7vT3uuZda5477dGjH5q79Y0d"
        "/+Rwc8/u1eJ0X////////////////////////////////////////CAJUwJsA9MEQApDB9QWsxH4"
        "RqN1nh0jcshH4xIEHDMH4BYjA6gSowLEEhMCcB+DAWgJwwAkALVsOdOMd3mKZk16/NmLOPa+PjM0"
        "urXvrGcatv6/xfeYGta9D6rpU1qWo1q2N0KaWtfe/d3WjZTVK3W1ekz0dGtdNNa0GMEu6mVZRuk6"
        "z7fZZxVNWg7JMdptT2dmspFdKrdTpKQW+1aK2s61MZ2dbKqbVPs60Fo2ZSFr0XOaSCKlM51Ry9Ot"
        "akajF27P//uSxAAB2pEZBg/Vq4riQWCB9rW5MBqAiTAZQMYwHoFDMDJCdjB1B5UzJvqhMxAHczBj"
        "Qj4AAbI8CFGBwAKZgiIGMBrUaANEkOOGiSRogiqlugy5R66+iYnmuz1LWpS1+l84pdSrVozdXost"
        "aWtdbbb0tBqqZpQeut0d2XQfQVdlpGfl3fuNav9t3a/ipdpLNdixxxurqn+Xe8+nlbjVhmuRf/5b"
        "PUmtXUhcM0HVPU/WK3s+JU//////////////////////////////////////////////////////"
        "///////////////zATwAIwJ4AyMEVAlTB+gU4xI0QZN26fXzdAxC8xIoGsMH5BXTA5QS0wKgEkMC"
        "RB/zAUQJ8wAYAKVvEkHGSBcPmmdn2YwSJiu7J1uYmi36Km+t1LdFJlzho9NTspq1Z9daLpVNSshr"
        "9BkM4ik1NTqWYsYIV3RrVP/SUgploL10WZ6ls2hW7Kop2tNLOpv2Umk9CyLzy0a0dJ7JJzyrLZGq"
        "5z251F6X1oqdC1t10EDyNwoUsVCvjt/6jv/7ksQAAdj5YQYPta3LFUYggfa1uTAaQIgwGADJMBxB"
        "RjAtgn8wa0eqMug7PjLTR4gwWQJJCgHEDgRgwOcBIMESAtTAtgC8OASlQidFiZ1K9Tt5JovvVuYn"
        "tH1GSbTSggkvspZ5W7X2RqWp3opvXfuzveeZSCaet1JtslTUmgvbu6la1sv7q22SW60UUV2Uky1O"
        "mzmLvj/D55XYzxCxlt/+SG8rmzeNY+t6jajtYFXeOer99FYfGfZ2Bb3R////////////////////"
        "///////////////////////8wFQALMCjAJzBGAIQwf8EzMSWDwjeB3NI3UwPcMSVBlTB+AVQwOAE"
        "qMCfBJzAhAgQwEgCeMADAC1bBJxwEmmeN1McXVW5cSXd90WQLDyK9Jaj7r9N3Tbpnk6abMmqx+qp"
        "aB+mtOtOgtr70H6mRnjimdW77stFdLWqgqYMYrRaks+pmQQZlm3W1aS91tU5it2dNFkL3d11OpVu"
        "ylqZOu6ey9001TinTdad2XWYLak5xlIstTMzLScw0aNlooqUk0z2Xc5M+o7/+5LEAAHZrgsGD7Wt"
        "yv7BYIH2tbkwGYCJMBbAyDAZgUswKUKEMGCHvTKne80yk4edME5CUjAFwO0wJMALMDqAPTBFwKIw"
        "LkAmDgE1UQnJCNEE3vXd2n2XXVXRQPfZbLVUrnWq5napdKtazRPUx552/Ur9kn0X6S01NobanXZ9"
        "JStTndm1qudZ7LW+zU1LWtraL6tanWvueZrsuipTVp1VOmu7qfW61Oumrtoam6ne10VpVqpOy524"
        "eglCZH/RGHgSv///////////////////////////////////////////5gLIAoYFMAMGCNgOphAQ"
        "IoYlCG1m8kNFJuxocOYk0C+GD8gppgbYJWYEoCUGA7hBJgH4FCYAAAFLTEkHeSBcTtOrQdzk1917"
        "OYGqV91nDBld5vSdlrOn2vPKUaa6z60mm6W6krKV1ss/QSrZKmYpupSnoLs13Rotrosgqo+jd66K"
        "WgyLMmmjRrZO60lHkk2dCrWtkUlo0FJqdZ6720WorSn0q7oKqQOvq8zdlKqW+izv0da1MmfVc9WZ"
        "rfiF35uM//uSxAAB2c4dBg+1rcL6xqCB9rW5MBjAhjAVAMkwF0FMMCQCizBWR8wyYzxIMlFHrjBC"
        "glswDAD2MCaAGDA7wC4wRgCPMC6AIRIBOVCLYsMzql1qVryWUipT13PmB5q901HKE/U1K9s/rV6q"
        "TVoqSamqqnU6Kr0FsylqPdC3osjdaluy172qRWgqu6/2dNbv1qrO9SD0TjKapC3Tpde6n3s/9Nnf"
        "1rUlVU+y26qa1qPqUjRayFSV11Ou1NZ3eEV2KS3/////////////////////////////////////"
        "///////mAuADpgVYAaYI8AxGEEgepiVQYcb0GuwG7iBlhiUYLGYPsChGBqAlRgRIJWYDQEGGAaAU"
        "QFAC14CTjsJMzatBSmXW5Io3dJda5MZ1I1trf7zzJdR9buzmTJHJ71JGtNFSqdbpU9qFStkboWdV"
        "Tn+pda0VKRoJqUYUqXc8pGtbvNnva6NNNJTrd1sxkm6bp3Xrvda0WW/WyalNSVoLdTMmpzqbpvQ2"
        "rU5q3dSmZSfqVQ7st2UhWvOrUynTOGVp9v/7ksQAAdm1LwYP1avK/cgggfa1uTAYAIcwE8DKMBSB"
        "TzAfQpAwSwfbMhx8szILB70wNsJiMBJBATAoQCcwPAAjMEdAegNehgCxNDnDZJc0UtT6mRtLD61t"
        "0TB9talNWy23ZSrTlLXavN2Ta9mOotVV+hZlTdlrZJJltp31LZrNSdVqc71J010TG8rzPyq1t/07"
        "2+7PaC/16BLvz/ucJhpzzlWP3+H4eatzY47yzpL5dl9N+q6nJJf/////////////////////////"
        "///////////////////////////////5gMYBEBgVgwSMBTMIMA1DEsQq03rRRzN31CzzEpgUgwfU"
        "E7MDPBKTAfgSwwFkIRMArApQYAFL7GIO8mFw3PH3O1orMpJuvd85MD6NbrpOYIM1VaS7Kzh6yV10"
        "K0qz9B1Le7K01LtSqL6kbLdKpa1qrWtSd0ndVj9qupnTRbbdFmvRWmeZFWm6a6msmlWrvWyzVBnQ"
        "qss122paKKKqV2pKXTZqa690rsylNorsm6uyKjNTK2UtFbIIsuyLsvQbUdf/+5LEAAHZ0WEGD7Wt"
        "yvpGIIH2tbkwF0CEMBIAyzARwVAwGgKVMD9H5jHRPQwxwkfIMCmCazAXAQgwKYA0MD1AEjBHgGUw"
        "LwATGgE5Votiwvp9arrusmVWdlZ84buyb0GWrWepNPKay2PWWyqK7tuis3dTobL6lXVpNSWknrpa"
        "6prUpnT0F0688tluhv12sit36N1Keta2ZE0bgav92fvxZLa3deuSO/aOZ3Mvm+e4ifUT37UjqH2U"
        "xGeXJ8Zzsid///////////////////////////////////////////////MBmAKyIFfMEkAPjCDw"
        "LMxLYJGN7dRWDeHAmwxKsEtMHyBMDAyASYwHMEtMBKCEjAHgKQLgBq+BjjsJMvlw+eUpTqrWX3U1"
        "LU7oFreuyLqZe9NK+s811MtBJBzdes6vSQapdNFdarpuumpFNFN0lvXXT6+rUarRQTnN2SXQPuum"
        "khpPQQugkqnsyaSV6LvQ1syrr0FqW3RRUuhSamrW5xanS1uybItUsx11nVHFMtF+mzI9bJpaq0NF"
        "72WYSmM3//uSxAAB2UHDBg+1rcsMQ6CB9rW5MBaAhTAQwMowDoFTMBTCljAyB/ExgX1TMXOH1TAb"
        "QnAwHEERMCtAQTA9gAMwSEBOMC/ACh4BRTyFqQzQwWpm3SZUs63X2RP/7Xsqt3TTtO3rVeutBJNs"
        "1qXXdCtl9eypx2W2bovWcu9bpKZFqCKl7OdrprurR2ZS1N7rWrpU7u960WdT0GZddk1rQtv2ZMwU"
        "nQ9BtZw79d5/a3LYaYNuWSprgYOp5ztX7dzv////////////////////////////////////////"
        "/zAawDIMBZTBJwCkwhACOMS9B2Te/Dgk3jsIDMSsBEDB7wScwMMElMBmBLDAOwhUwBMCnEAAYvsY"
        "g7yYaH1a1JOyUpIIb3pMYlJJ1vZFE4aLVstBXsYn3qQamhoqWbGDI0Vbra6kLJu6jVJa0zBJLWgy"
        "mqPH011tVdG3d1IqZStdGyL03WtA+gu9CnQOumy0dKvUukkmk7VrrRrd66L0UFLNNT11sYPZN13n"
        "EaNt1qXPpMnVWppsi+qmy3PIiliZLar+lP/7ksQAAdn+NQYPta3K9MBggfa1uTAVwIIwDwDLMAvB"
        "UjAOgpswJMf4MSq9iDEfR9wwCgJ3MCEBGDAsgEoWB8jBIADcwL4ADHgFJPEWxAL6alvUnVdMuprs"
        "66DOdNme+63rUfuyn7Kn166euf3qVU6PR67VqVZdS17q9q2st2T01uuq1a7Pq693rT9empq6tE1e"
        "mtBO3VUrU9aSt9VfTQeyWqitNd2W2mtt06qa2rZ3dVS3U7LTp1sm1S+6N06z6sWH////////////"
        "//////////////////////////////////5gNwByYFqACGCTACRhCYDOYl8CxG+JlNRvJwMkYleB"
        "5mD1AjRgXQJEYC2CWmAUBCxgAwFMKgBrCBNyYZm5qt0q3uuTmXWpubE1J2d6S3RP1q3WpFepSSFS"
        "7JKRmiHnHmTPdF1L16Ck1r0k1psqlrUkjupVTabLddM5RZdazrMZ0mdr6arsy2TWnopJJstGgzqr"
        "Z06a2Z1vbsiipaVzeyXZ0c8qipantup66kHU7VOt2axj8xPk9xpjerISZRf/+5LEAAHZ7esGD7Wt"
        "yva4IIH2tbkwFICBMA1AyjAIgVMwB8KcMBUH/zDK/a0wwQfjMAKCejAlwSEwLcBXDAfQwSMAaBwM"
        "ERAKKtQvEM0ME/W7OqTW1u9mQMe+1aqr9dBfOIIrWtCteutk2QdJNSq1Xq9rqmtTI0WU66LqVsuy"
        "07tW9JzrbNVptZ3sq1nd1aqNndJCzPspalm7obWWs0U7Kf7nk6aq13ZTKWk+vrQ3+icv/O/mWJb2"
        "lEfB/0Mpu3/////////////////////////////////////////////////mA4gIBgWwAmEBKZhC"
        "QBwYmCBum+QDJpvLoIqYlYBpGDzgiJgWoI+YCYCWGAKhC4VApyAAMU7FgSZUeNzVVdmUpRILTXdF"
        "rmhNZmZNK9I0p1tNTNTupZkeW6lrrVn60md1spCgvUpN6dls9Sjek6a3ZWtRu7MpmUndtNbMcZnp"
        "brWtm2dalopL6bUFmFaCDKvtdd3QUtFNJTrWtTLddJrHk3P7OyLrY7jdB4jkvDfWEgPuqcru8tZL"
        "bHO+O5ml//uSxAAB2eFhBg+1rcr4RKCB9rW5MBPAfjALgMkwBUFSAAU6YAOQAGCve4Bgn4/MYCuE"
        "/mBUAlBgXgDAYH6ADg4JFFgYEoAUlGBbkAvl8woMpKuty+hqT01TE862emhT1ttVe2ea6TspqB7d"
        "Sz6ClL690F9kUdFbIvQ9WjroKXq06bqroJLQqVUvZnm/1sgvqXdZ3gPTf7Xtbzv1vDXtssfseEPf"
        "x+/AftJchz2NibHugal+5tDcmnO/////////////////////////////////////////////////"
        "////////MB0ARzAuQCAFBKphCYAGYmAAaG+SgVRvMAEEYlaBZmDwAghgVgI4YB+CWgAIWJQKYqAB"
        "bGhdJhmfUlezLZclHuuuufMSzvZS59al6Tnkn1poutSqTqXL5/UtbMcXrW9PR1uarmjMtamOHNSF"
        "NlUE9S6BmynUcWZKd9a0nOHXQW2+yd03qXVWg61O7qZNrV2ddna6k3dmatTs6mUlapFGznUD2i1V"
        "bK060k1OzutOmktA7qOXZkF3dKc27R5+pP/7ksQAAdmhpwYPta3DAESggfa1uTASgH0wCcDIMACB"
        "UwoFOGAWkAZgnXuCYKWP0mBJBQRgXIJeYGCA1mB/ACgCCRyIGDKAFBRkWhTNC5V6Gcn91uh1IlBl"
        "9akFbMt7M7NmabLTp1p1qWiedbIu9dFJH9WmpT1qRz+tSSKkKql1pUL9c6hWkhvXtZbIPen2dTXS"
        "1LqZ766aDJepk2XdT7vc1hKhJB4q1EuFE7l9ht49JZhAKj6B6D0P////////////////////////"
        "//////////////////////////////8wHcBMMC6ALTBKwBYwhIATMTBAgDfIBbQ3l0AuMSoAjjB3"
        "QPkwKUEZMAwBKiAIXBAFOOgBjGRqJ5UaGynr31Eqk296JpLHdS71TySGpVVnU5qfWmyeyWerSOqR"
        "qVvTopGi7tmzqQWarSqWdVpqrSQdbs2tqlVIHL169a9pguySVNmovQc7RUXFLWtbvZrMfZaKkdb0"
        "Xu+62MVMYutFnprmTrdSK10j16bVJKde7tTadUtFFS6002uddk5w3G02k47/+5LEAAHalcEGD7Wt"
        "yuG5IIH2tbkwEcB6MAeAxxGCpGANhTpgOBAAYYj7YGGGD9BgZIUKYGQCaGBiAOhggIBGYJEAPBgM"
        "ATAKaiAnZAL5fp0FK63Ly1bqskxgUWUrVrqu9GipuifVeykGVP17rP6SFa3/utOqp71qUh9+nR1r"
        "WnszLc6vstJS3e7T7frUqparrdbqTZK2qzaCK6SS663au10tSm007Hbd+rb6k8qg4Xb/h6cfZ2U/"
        "JddbpX9///////////////////////////////////////////////////////////mA9AKZgXYB"
        "sYJUAWmEJgIxiXgIqb4qT1m8nAa5iUoDSYOsB2GBOAihgEIJWYAKELGAEgUwoAGsKGkmGZueTZdB"
        "arSRvX1Kc4a7O1aCntepTr9TprayLKy4i+mzoHHavWiujWpaGt100Dd7ZnW2mgnQfaqimsy2Qro0"
        "kXY49013XTSZJSNrKdNFBTqWpJe7OzdV1JIMg1JSrKRd1Nda1qWgqenXkvNdy51CPMS4ZqWKP27H"
        "LVhJaJkg//uSxAAB2ZXDBg+1rcMBviCB9rW5MBCAeTAFwMQQgqJgGgU0YFaP+mJJex5iQo/KYH0F"
        "DGBsgnZgZID+YIAAYGCRgHYCBfyYBQULFoQzQuHVNRUmqpRM63R01HGduktSq73UzopMucZ1vQ09"
        "HPKUynfqdmbXXUaKpKW6L0VrXpUN1tXWld12dbOpatDdS7szaFdrupbste/dda11LSeqy6aP9mpH"
        "mTd6C7VXOXDYu0ruHoWhqQQCNoGDJ4FZQ3Zd////////////////////////////////////////"
        "////+YD+AsGBeAIZglYCAYQgA4mJdgyhvfxssbxyCtGJPAHxg54G+YEmCImAIAlBgDQQqYAsBTiE"
        "AMXyNRWVIJorrdJBeO9FLfsaFVBkl6dE9WlSUpfZSj1NFJqkrn1LUmzqOU7OnoH2d10HdSZw5dTL"
        "Qe6lnjVJaqNHTezVqSq22orunProooorQzmio5ZR5NSCK1qq0Jqmuz0GSpbq62OrdB16ClpzVrqT"
        "3SNbLXUtdNazdoW8xz9UbUwjWaLpJFcV6P/7ksQAANvUyx4PYeuCuZokgcy9cTBoAoMD8JcwkQLz"
        "A4CcMTYdQx1cRDB2HkMO4FYwHAEzB+BuBQLgJA9N5SFB0giSYThx0ZwUNtkEiVjP0V3PYYruAliQ"
        "cytx4IZxOtYdSPuXRvpDlDG3TGzyKyZjZ5FfOwMkqvneRJHkz9/I8mhvMv9wImX+38fDzUOPim6U"
        "zfdImXmgfDATA4nBAPji4gB8MBAAicMHxpcoHz44oXIHBqxAHD7iiSbux7lIu9617tLPv///////"
        "//////////////////////////////////////////////////////mTlWaeIZj9cG+2wYZZZxhl"
        "kxUMxLs1QTxAGzIBHAw4OOo40C85oJixoVKMQFcgBATORtLsughKaErcptE1SvK4TEpWw2LPq12U"
        "OVFoi7soOVUqZRP064sSugK5yYVbRXRm1muwxYT672LBe0fRoL2j6LCfXexYT676NV7qFbMXwa4j"
        "FUUIKGnNZQhRVvGKNNYyhCjm8Yo41jKEa7uMhz+ZSmu7jMc/mMpv//+//80="),
}

def fixture(name):
    return base64.b64decode(FIXTURES[name])

PROBE = r'''
import "AUDIO_IMPORT";
fn read_all(path: String) -> String {
    match read_file(&path) {
        Ok(v) => { return v; },
        Err(e) => { return ""; }
    };
}
fn main() -> Int {
    let data = read_all(arg(1));
    let info = audio_mpeg_info(&data);
    print("ok="); println(info.ok);
    print("reason="); println(info.reason);
    print("version="); println(info.version);
    print("layer="); println(info.layer);
    print("rate="); println(info.sample_rate);
    print("channels="); println(info.channels);
    print("frames="); println(info.frames);
    print("total="); println(info.total_samples);
    print("bitrate="); println(info.bitrate_kbps);
    print("free="); println(info.free_format);
    print("crc_frames="); println(info.crc_protected_frames);
    let decision = audio_codec_decide(&data);
    print("decide_ok="); println(decision.ok);
    print("supported="); println(decision.supported_decode);
    match audio_mp3_decode(&data) {
        Some(buf) => {
            print("pcm_frames="); println(audio_frames(&buf));
            print("peak="); println(audio_peak(&buf));
            print("rms="); println(audio_rms(&buf));
            if arg(2) != "-" {
                let wav = audio_wav_encode(&buf);
                let wrote = write_file(&arg(2), &wav);
                print("wrote="); println(wrote);
            }
        },
        None => { println("decode_failed=1"); }
    };
    return 0;
}
'''

def run(cmd):
    return subprocess.run(cmd, capture_output=True,
                          text=True, timeout=300)

def parse_kv(out):
    kv = {}
    for line in out.splitlines():
        if "=" in line:
            k, v = line.split("=", 1)
            kv[k.strip()] = v.strip()
    return kv

def read_wav(path):
    with wave.open(str(path)) as w:
        raw = w.readframes(w.getnframes())
    return list(struct.unpack("<%dh" % (len(raw) // 2), raw))

def metrics(a, b):
    n = min(len(a), len(b))
    x, y = a[:n], b[:n]
    mx = sum(x) / n; my = sum(y) / n
    cov = sum((x[i] - mx) * (y[i] - my) for i in range(n))
    vx = sum((v - mx) ** 2 for v in x)
    vy = sum((v - my) ** 2 for v in y)
    corr = cov / math.sqrt(vx * vy) if vx > 0 and vy > 0 else 0.0
    maxdiff = max(abs(x[i] - y[i]) for i in range(n)) if n else 0
    return corr, maxdiff

class BitWriter:
    def __init__(self):
        self.bits = []
    def w(self, v, n):
        for i in range(n - 1, -1, -1):
            self.bits.append((v >> i) & 1)
    def bytes(self):
        out = bytearray()
        for i in range(0, len(self.bits), 8):
            byte = 0
            for bit in self.bits[i:i + 8]:
                byte = (byte << 1) | bit
            byte <<= 8 - len(self.bits[i:i + 8])
            out.append(byte)
        return bytes(out)

def crc16(bits, init=0xffff):
    c = init
    for b in bits:
        top = (c >> 15) & 1
        c = (c << 1) & 0xffff
        if top ^ b:
            c ^= 0x8005
    return c

def bits_of(data, start, n):
    return [(data[(start + i) // 8] >> (7 - (start + i) % 8)) & 1
            for i in range(n)]

def mpeg_header(version, layer, prot, bri, ratei, mode, ext):
    h = BitWriter()
    h.w(0x7ff, 11); h.w(version, 2); h.w(layer, 2); h.w(prot, 1)
    h.w(bri, 4); h.w(ratei, 2); h.w(0, 1); h.w(0, 1)
    h.w(mode, 2); h.w(ext, 2); h.w(0, 1); h.w(1, 1); h.w(0, 2)
    return h.bytes()

def layer1(channels=2, mode=0, ext=0, prot=1, frames=30,
           version=3, bri=8, free_len=0):
    bound = [4, 8, 12, 16][ext] if mode == 1 else 32
    out = b""
    for f in range(frames):
        body = BitWriter()
        alloc = [[0] * 32 for _ in range(2)]
        for sb in range(6):
            for c in range(channels):
                alloc[c][sb] = 7 - sb // 2
        for sb in range(32):
            for c in range(channels):
                if sb >= bound and c == 1:
                    continue
                body.w(alloc[c][sb], 4)
        alloc_bits = list(body.bits)
        for sb in range(32):
            for c in range(channels):
                if alloc[c][sb]:
                    body.w(8 + sb + c, 6)
        for t in range(12):
            for sb in range(32):
                for c in range(channels):
                    a = alloc[c][sb]
                    if not a or (sb >= bound and c == 1):
                        continue
                    lev = (1 << (a + 1)) - 1
                    phase = (2 * math.pi * (f * 12 + t) / 36.0
                             * (sb + 1) + c)
                    v = int(round((math.sin(phase) * 0.8 + 1)
                                  / 2 * (lev - 1)))
                    body.w(max(0, min(lev - 1, v)), a + 1)
        frame = mpeg_header(version, 3, prot,
                            0 if free_len else bri, 0, mode, ext)
        if not prot:
            crc = crc16(bits_of(frame, 16, 16) + alloc_bits)
            frame += struct.pack(">H", crc)
        frame += body.bytes()
        if free_len:
            flen = free_len
        else:
            table = ([0, 32, 64, 96, 128, 160, 192, 224, 256,
                      288, 320, 352, 384, 416, 448]
                     if version == 3 else
                     [0, 32, 48, 56, 64, 80, 96, 112, 128,
                      144, 160, 176, 192, 224, 256])
            rate = 44100 if version == 3 else 22050
            flen = (12 * table[bri] * 1000 // rate) * 4
        frame += b"\x00" * (flen - len(frame))
        out += frame
    return out

BR = {(3, 3): [0, 32, 64, 96, 128, 160, 192, 224, 256, 288,
               320, 352, 384, 416, 448],
      (3, 2): [0, 32, 48, 56, 64, 80, 96, 112, 128, 160,
               192, 224, 256, 320, 384],
      (3, 1): [0, 32, 40, 48, 56, 64, 80, 96, 112, 128,
               160, 192, 224, 256, 320]}

def frame_spans(data):
    pos = 0
    if data[:3] == b"ID3":
        size = (((data[6] & 127) << 21) | ((data[7] & 127) << 14)
                | ((data[8] & 127) << 7) | (data[9] & 127))
        pos = 10 + size + (10 if data[5] & 16 else 0)
    spans = []
    while pos + 4 <= len(data):
        h = int.from_bytes(data[pos:pos + 4], "big")
        if h >> 21 != 0x7ff:
            break
        ver = (h >> 19) & 3; layer = (h >> 17) & 3
        bri = (h >> 12) & 15; pad = (h >> 9) & 1
        rate = [44100, 48000, 32000][(h >> 10) & 3]
        if ver == 2:
            rate //= 2
        if ver == 0:
            rate //= 4
        if ver == 3:
            br = BR[(3, layer)][bri]
        elif layer == 3:
            br = [0, 32, 48, 56, 64, 80, 96, 112, 128, 144,
                  160, 176, 192, 224, 256][bri]
        else:
            br = [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96,
                  112, 128, 144, 160][bri]
        if layer == 3:
            fl = (12 * br * 1000 // rate + pad) * 4
        elif layer == 2 or ver == 3:
            fl = 144 * br * 1000 // rate + pad
        else:
            fl = 72 * br * 1000 // rate + pad
        spans.append((pos, fl))
        pos += fl
    return spans

def free_format(data):
    d = bytearray(data)
    for pos, _fl in frame_spans(data):
        d[pos + 2] &= 0x0f
    return bytes(d)

def layer3_crc(data):
    """Re-frame a mono MPEG-1 Layer III stream at
    160 kbit/s with CRC protection inserted."""
    out = b""
    for pos, fl in frame_spans(data):
        fr = bytearray(data[pos:pos + fl])
        fr[1] &= 0xfe
        fr[2] = (10 << 4) | (fr[2] & 0x0d)
        side = bytes(fr[4:21]); main = bytes(fr[21:])
        crc = crc16(bits_of(bytes(fr), 16, 16)
                    + bits_of(side, 0, 17 * 8))
        new = bytes(fr[:4]) + struct.pack(">H", crc) + side + main
        out += new + b"\x00" * (522 - len(new))
    return out

def main():
    if not YEVC.exists():
        print("yevc missing; build first: cargo build --release")
        return 1
    scratch = (Path(os.environ.get(
        "TMPDIR", ROOT / "target" / "check-tmp")) / "closure33d")
    scratch.mkdir(parents=True, exist_ok=True)
    probe_src = scratch / "probe.yev"
    rel = os.path.relpath(ROOT / "std" / "audio.yev", scratch)
    probe_src.write_text(PROBE.replace("AUDIO_IMPORT", rel))
    probe = scratch / "probe"
    r = run([str(YEVC), "build", str(probe_src), "-o", str(probe)])
    check(r.returncode == 0,
          f"probe builds ({r.stdout.strip()} {r.stderr.strip()})")
    if r.returncode != 0:
        return 1
    ffmpeg = shutil.which("ffmpeg")

    def case(label, data, expect, oracle="ffmpeg"):
        srcf = scratch / f"{label}.bin"
        srcf.write_bytes(data)
        wavf = scratch / f"{label}_yev.wav"
        r = run([str(probe), str(srcf), str(wavf)])
        kv = parse_kv(r.stdout)
        ok = all(kv.get(k) == str(v) for k, v in expect.items())
        check(r.returncode == 0 and ok,
              f"{label}: info/decode facts "
              f"(got {{ {', '.join(k + '=' + str(kv.get(k)) for k in expect)} }})")
        check(kv.get("decide_ok") == "true"
              and kv.get("supported") == "true",
              f"{label}: decide supported_decode=true")
        if ffmpeg and oracle == "ffmpeg":
            ref = scratch / f"{label}_ff.wav"
            fr = run([ffmpeg, "-v", "error", "-y", "-i",
                      str(srcf), "-c:a", "pcm_s16le", str(ref)])
            if fr.returncode == 0 and ref.exists():
                a = read_wav(wavf); b = read_wav(ref)
                corr, maxdiff = metrics(a, b)
                check(len(a) == len(b) and corr > 0.999999
                      and maxdiff <= 2,
                      f"{label}: PCM exact vs ffmpeg "
                      f"corr={corr:.9f} maxdiff={maxdiff}")
            else:
                check(False, f"{label}: ffmpeg reference decode")
        return kv, wavf

    base = {"ok": "true", "reason": 0, "free": "false",
            "crc_frames": 0}
    def exp(**kw):
        d = dict(base); d.update(kw); return d

    # Layer II allocation tables a/b/c/d + LSF.
    case("mp2_table_a", fixture("mp2_stereo_192k_48k"), exp(
        version=3, layer=2, rate=48000, channels=2, frames=21,
        total=24192, bitrate=192, pcm_frames=24192,
        peak=4392, rms=2859))
    case("mp2_table_b", fixture("mp2_table_b"), exp(
        version=3, layer=2, rate=44100, channels=2, frames=20,
        total=23040, bitrate=256, pcm_frames=23040,
        peak=13315, rms=3920))
    case("mp2_table_c", fixture("mp2_stereo_32k_48k"), exp(
        version=3, layer=2, rate=48000, channels=2, frames=21,
        total=24192, bitrate=32, pcm_frames=24192,
        peak=4817, rms=2625))
    case("mp2_table_d", fixture("mp2_table_d"), exp(
        version=3, layer=2, rate=32000, channels=2, frames=14,
        total=16128, bitrate=64, pcm_frames=16128,
        peak=11901, rms=3358))
    case("mp2_mono", fixture("mp2_mono_64k_32k"), exp(
        version=3, layer=2, rate=32000, channels=1, frames=14,
        total=16128, bitrate=64, pcm_frames=16128,
        peak=3804, rms=2022))
    case("mp2_lsf", fixture("mp2_lsf_64k_22050"), exp(
        version=2, layer=2, rate=22050, channels=2, frames=10,
        total=11520, bitrate=64, pcm_frames=11520,
        peak=4490, rms=2827))
    case("mp2_lsf_mono", fixture("mp2_lsf_mono"), exp(
        version=2, layer=2, rate=24000, channels=1, frames=11,
        total=12672, bitrate=48, pcm_frames=12672,
        peak=23602, rms=6821))
    case("mp2_joint", fixture("joint_noise"), exp(
        version=3, layer=2, rate=44100, channels=2, frames=20,
        total=23040, bitrate=128, pcm_frames=23040,
        peak=27697, rms=5650))
    # CRC-protected Layer II (twolame): deterministic
    # facts; ffmpeg trims encoder delay on this stream,
    # so no sample-exact oracle here.
    case("mp2_crc", fixture("mp2_crc_joint"), exp(
        version=3, layer=2, rate=44100, channels=2, frames=20,
        total=23040, bitrate=128, crc_frames=20,
        pcm_frames=23040, peak=4162, rms=2833), oracle="none")
    # ID3v2 prefix + ID3v1 suffix around Layer II.
    id3 = (b"ID3\x03\x00\x00\x00\x00\x00\x21" + b"\x00" * 33
           + fixture("mp2_stereo_192k_48k")
           + b"TAG" + b"\x00" * 125)
    case("mp2_id3", id3, exp(
        version=3, layer=2, rate=48000, channels=2, frames=21,
        total=24192, bitrate=192, pcm_frames=24192,
        peak=4392, rms=2859), oracle="none")

    # Layer I handcrafted (ffmpeg mp1 decoder oracle).
    l1 = {"version": 3, "layer": 1, "rate": 44100, "frames": 30,
          "total": 11520, "bitrate": 256, "pcm_frames": 11520}
    case("layer1_stereo", layer1(), exp(
        channels=2, peak=26331, rms=8255, **l1))
    case("layer1_mono", layer1(channels=1, mode=3), exp(
        channels=1, peak=26331, rms=9132, **l1))
    case("layer1_joint", layer1(mode=1, ext=1), exp(
        channels=2, peak=26331, rms=8255, **l1))
    case("layer1_crc", layer1(prot=0), exp(
        channels=2, peak=26331, rms=8255, crc_frames=30, **l1))
    case("layer1_lsf", layer1(version=2, bri=6), exp(
        version=2, layer=1, rate=22050, channels=2, frames=30,
        total=11520, bitrate=96, pcm_frames=11520,
        peak=26331, rms=8255))

    # Free format: PCM identical to the nominal stream.
    def free_case(label, data, expect, ref_wav):
        _kv, wavf = case(label, data, expect, oracle="none")
        check(read_wav(wavf) == read_wav(ref_wav),
              f"{label}: PCM identical to nominal-bitrate stream")
    _kv, ref = case("mp2_free_ref", fixture("mp2_stereo_192k_48k"),
                    exp(version=3, layer=2, rate=48000, channels=2,
                        frames=21, total=24192, bitrate=192,
                        pcm_frames=24192, peak=4392, rms=2859),
                    oracle="none")
    free_case("mp2_free", free_format(fixture("mp2_stereo_192k_48k")),
              exp(version=3, layer=2, rate=48000, channels=2,
                  frames=21, total=24192, bitrate=192,
                  free="true", pcm_frames=24192,
                  peak=4392, rms=2859), ref)
    _kv, ref = case("mp2_free_joint_ref", fixture("joint_noise"),
                    exp(version=3, layer=2, rate=44100, channels=2,
                        frames=20, total=23040, bitrate=128,
                        pcm_frames=23040, peak=27697, rms=5650),
                    oracle="none")
    free_case("mp2_free_joint", free_format(fixture("joint_noise")),
              exp(version=3, layer=2, rate=44100, channels=2,
                  frames=20, total=23040, bitrate=127,
                  free="true", pcm_frames=23040,
                  peak=27697, rms=5650), ref)
    _kv, ref = case("layer1_free_ref", layer1(), exp(
        channels=2, peak=26331, rms=8255, **l1), oracle="none")
    free_case("layer1_free", layer1(free_len=180), exp(
        version=3, layer=1, rate=44100, channels=2, frames=30,
        total=11520, bitrate=165, free="true",
        pcm_frames=11520, peak=26331, rms=8255), ref)
    _kv, ref = case("mp3_free_ref", fixture("mp3_shine"), exp(
        version=3, layer=3, rate=44100, channels=1, frames=21,
        total=23040, bitrate=128, pcm_frames=23040,
        rms=3182), oracle="none")
    free_case("mp3_free", free_format(fixture("mp3_shine")), exp(
        version=3, layer=3, rate=44100, channels=1, frames=21,
        total=23040, bitrate=127, free="true",
        pcm_frames=23040, rms=3182), ref)

    # Layer III CRC (handcrafted re-framing): PCM
    # identical to the unprotected stream.
    free_case("mp3_crc", layer3_crc(fixture("mp3_shine")), exp(
        version=3, layer=3, rate=44100, channels=1, frames=21,
        total=23040, bitrate=160, crc_frames=21,
        pcm_frames=23040, rms=3182), ref)

    # Fail closed.
    def fail_case(label, data, reason="2"):
        srcf = scratch / f"{label}.bin"
        srcf.write_bytes(data)
        r = run([str(probe), str(srcf), "-"])
        kv = parse_kv(r.stdout)
        check(kv.get("decode_failed") == "1"
              and kv.get("supported") == "false"
              and kv.get("reason") == reason,
              f"{label}: fails closed "
              f"(reason={kv.get('reason')}, "
              f"supported={kv.get('supported')})")
    bad = bytearray(fixture("mp2_crc_joint")); bad[10] ^= 0xff
    fail_case("mp2_crc_bad_alloc", bytes(bad))
    bad = bytearray(layer1(prot=0)); bad[8] ^= 0xff
    fail_case("layer1_crc_bad", bytes(bad))
    bad = bytearray(layer3_crc(fixture("mp3_shine")))
    bad[10] ^= 0xff
    fail_case("mp3_crc_bad_side", bytes(bad))
    # A flipped sample bit is outside CRC coverage:
    # the stream still decodes.
    ok_sample = bytearray(fixture("mp2_crc_joint"))
    ok_sample[200] ^= 0x01
    case("mp2_crc_sample_flip", bytes(ok_sample), exp(
        version=3, layer=2, rate=44100, channels=2, frames=20,
        total=23040, bitrate=128, crc_frames=20,
        pcm_frames=23040, rms=2833), oracle="none")
    fail_case("garbage", b"not audio at all........")
    fail_case("truncated_mp2", fixture("mp2_stereo_192k_48k")[:2000])
    # Layer I allocation 15 is forbidden.
    bad = bytearray(layer1())
    bad[4] = (bad[4] & 0x0f) | 0xf0
    fail_case("layer1_alloc15", bytes(bad))

    # Enumeration evidence strings.
    doc = (ROOT / "docs" / "closure33-d.md").read_text()
    for needle in ["Layer I", "Layer II", "free-format",
                   "CRC", "ADTS CRC", "118 std units",
                   "5 libraries complete in full here",
                   "31 complete except deferred device proof",
                   "chapters 0/31", "(3) partial",
                   "yev.device", "20.17"]:
        check(needle in doc, f"closure33-d.md names {needle!r}")
    units = len(list((ROOT / "std").glob("*.yev")))
    check(units == 118, f"118 std units (got {units})")

    print(f"\n{CHECKS} checks, {len(FAILURES)} failures")
    if FAILURES:
        for f_ in FAILURES:
            print("FAILED:", f_)
        return 1
    print("closure33_d OK")
    return 0

if __name__ == "__main__":
    sys.exit(main())
