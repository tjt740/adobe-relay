from driver import launch
checks='canonical site auth backend restricted retired primary'
launch('finish.py',checks,checks,'','state rollback listener '+checks)
