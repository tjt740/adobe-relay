from driver import launch
recipient="-----BEGIN PUBLIC KEY-----\nMIIBojANBgkqhkiG9w0BAQEFAAOCAY8AMIIBigKCAYEAtCYVk2Ffinvb12CErzPP\nraWPgmBrGAXXUCD3pchPqeiGjFOP528zFvUXn+ly7tH4IsUlOQn9h/A59pfgXtJ+\nDT/JQfPD/WMy9buewVySlkl0Y6epwyQSTF1M5CPigTVcD3Q+jfQVeVHKk7/CRsPH\ntszU4GgKSiVr8iCRIfOliuq9QzQu537zwzibczK2dVTMZ3ks3nBs6u0OeDM5abPV\n+Br9+Dc9GLbmmf+zbNgS5gIU8Dbx8JaAuB6dF1gfbg5mTFjWRRaNN1SbZSI4TRGX\nMLXhs/kgwl9qNAdrGUXK3Zimm+0FKqKJWWGhvrF7tRXCwUHmtjuRm0pJkr9OKsD1\nM4zaWRCK+gU+Gk9jwppQ55ceoAo5i/hKR/X49hawIsLTPmryAXa70A7HkBY0V62g\nnOrWfKLrEC6vLhHCWy0wumqH/ldWE8I6gGwGUCUTNCeVjbnZBEYL60/O0uxOaF+6\n5NI6rnGzaK5ua6MWFdGH7IFXQ99QZaZgTqPj7N+f8Sh5AgMBAAE=\n-----END PUBLIC KEY-----\n"
claim_digest="c7664e5b3e5992f875d0a6b94c390542422907277bedc32bcdbb62fad8fd920a"
checks='sealed received restored unchanged'
launch('handover.py',checks,checks,
    'recipient='+repr(recipient)+'\nclaim_digest='+repr(claim_digest)+'\n',
    'state key encryption listener edge expired cleanup')
