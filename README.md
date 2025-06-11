# atomate_dft

## Enviorment

```bash
$ conda --version
conda 24.9.2
$ conda list | grep -E 'atomate2|jobflow|emmet-core|pymatgen|maggma'
# packages in environment at /home/afujii/anaconda3/envs/atomate2:
atomate2                  0.0.12             pyhd8ed1ab_1    conda-forge
emmet-core                0.84.2             pyhd8ed1ab_0    conda-forge
jobflow                   0.1.19             pyhd8ed1ab_2    conda-forge
maggma                    0.71.5             pyhd8ed1ab_0    conda-forge
pymatgen                  2024.8.9         py39hb9c10d8_0    conda-forge
```

### Atomate2 のconfigの設定
```bash
$ cat ~/atomate2/config/
atomate2.yaml  jobflow.yaml   
(base) afujii:~$ cat ~/atomate2/config/atomate2.yaml 
VASP_CMD: "mpiexec -iface ib0 -launcher rsh -machinefile $PBS_NODEFILE -ppn 16 /home/share/VASP/vasp.5.4.4" 
(base) afujii:~$ cat ~/atomate2/config/jobflow.yaml 
JOB_STORE:
  docs_store:
    type: MongoStore
    database: atomate2
    host: 192.168.0.100
    port: 27017
    collection_name: outputs
  additional_stores:
    data:
      type: GridFSStore
      database: atomate2
      host: 192.168.0.100
      port: 27017
      collection_name: outputs_blobs

```
### MongoDBの起動(別ターミナルで起動)
```bash
$ cat ~/mongod.conf
storage:
  dbPath: /home/afujii/mongodb_data
net:
  bindIp: 127.0.0.1,192.168.0.100,192.168.100.100
  port: 27017
$ mongod --config ~/mongod.conf
```