# Copyright Spack Project Developers. See COPYRIGHT file for details.
#
# SPDX-License-Identifier: (Apache-2.0 OR MIT)

import os

from spack_repo.builtin.build_systems.makefile import MakefilePackage
from spack.package import *


class Vasp(MakefilePackage):
    """The Vienna Ab initio Simulation Package (VASP) is a computer program
    for atomic scale materials modelling, e.g. electronic structure
    calculations and quantum-mechanical molecular dynamics, from first
    principles.

    VASP uses efficient matrix diagonalisation techniques and an efficient
    Pulay mixer to solve the electronic eigenvalue problem self-consistently
    within a few iterations. VASP can perform total energy calculations,
    structure optimisations, force calculations, vibrational frequencies,
    and many other tasks.
    """

    homepage = "https://www.vasp.at"
    url = "file://{0}/vasp.6.6.1.tgz".format(os.getcwd())
    manual_download = True

    maintainers("cirrus-ex")

    version("6.6.1", sha256="261f9c1fd730468106191afeb185821d67cb7a58c982f6e063824dd5432106b0")

    variant("openmp", default=False, description="Enable OpenMP support")
    variant("shmem", default=True, description="Enable use_shmem build flag for shared memory")
    variant("hdf5", default=False, when="@6.2:", description="Enable HDF5 support for wavefunction output")
    variant("wannier90", default=False, description="Enable Wannier90 interface for maximally localized Wannier functions")

    depends_on("c", type="build")
    depends_on("cxx", type="build")
    depends_on("fortran", type="build")

    # Cray system dependencies for Cirrus
    # Use virtuals to allow flexibility, but default to Cray libraries on Cirrus
    depends_on("fftw-api")
    depends_on("blas")
    depends_on("lapack")
    depends_on("mpi")
    depends_on("rsync", type="build")

    # VASP 6.x requires SCALAPACK
    depends_on("scalapack", when="@6:")

    # Optional feature dependencies
    depends_on("hdf5+fortran+mpi", when="+hdf5")
    depends_on("wannier90", when="+wannier90")

    # Propagate OpenMP to FFTW and BLAS providers
    depends_on("fftw+openmp", when="+openmp ^[virtuals=fftw-api] fftw")
    depends_on("openblas threads=openmp", when="+openmp ^[virtuals=blas] openblas")
    # Note: Provider-specific OpenMP variants (e.g., cray-fftw+openmp, cray-libsci+openmp)
    # should be configured in the Spack environment packages.yaml for Cirrus

    # VASP 6.x requires GCC 9 or later for full Fortran 2008 support
    conflicts("%gcc@:8", msg="GFortran before 9.x does not support all features needed to build VASP")

    # Wannier90 3.x with MPI variant does not work with VASP
    # See: https://vasp.at/wiki/Makefile.include#Wannier90_(optional)
    conflicts("^wannier90@3:+mpi", msg="Wannier90 3.x with +mpi does not work with VASP")

    def url_for_version(self, version):
        return "file://{0}/vasp.{1}.tgz".format(os.getcwd(), version)

    def edit(self, spec, prefix):
        # Base CPP options for VASP 6.x
        cpp_options = [
            "-DMPI",
            "-DMPI_BLOCK=8000",
            "-Duse_collective",
            "-DCACHE_SIZE=4000",
            "-Davoidalloc",
            "-Duse_bse_te",
            "-Dtbdyn",
            "-Dfock_dblbuf",
            "-Dvasp6",
        ]

        # Objects for the library
        objects_lib = ["linpack_double.o"]

        # Libraries to link
        llibs = list(self.compiler.stdcxx_libs)

        # Compiler flags
        cflags = ["-fPIC", "-DAAD_"]
        fflags = ["-w"]

        # Include flags - use fftw-api virtual
        incs = [spec["fftw-api"].headers.include_flags]

        # Enable shared memory support on Cray systems
        if spec.satisfies("+shmem"):
            cpp_options.append("-Duse_shmem")
            objects_lib.append("getshmem.o")

        # Select the appropriate makefile.include based on compiler and variants
        # VASP ships with arch files for different compiler/option combinations
        if spec.satisfies("%gcc"):
            if spec.satisfies("+openmp"):
                make_include = join_path("arch", "makefile.include.gnu_omp")
            else:
                make_include = join_path("arch", "makefile.include.gnu")
        else:
            # Fallback for other compilers
            if spec.satisfies("+openmp"):
                make_include = join_path("arch", "makefile.include.gnu_omp")
            else:
                make_include = join_path("arch", "makefile.include.gnu")

        # If the specific arch file doesn't exist, try alternatives
        if not os.path.exists(make_include):
            # Try without the makefile.include. prefix
            base_name = make_include.replace("makefile.include.", "")
            if os.path.exists(join_path("arch", base_name)):
                make_include = join_path("arch", base_name)
            # Try gnu as ultimate fallback
            elif spec.satisfies("+openmp") and os.path.exists(join_path("arch", "makefile.include.gnu_omp")):
                make_include = join_path("arch", "makefile.include.gnu_omp")
            elif os.path.exists(join_path("arch", "makefile.include.gnu")):
                make_include = join_path("arch", "makefile.include.gnu")

        # Use BLAS, LAPACK, and SCALAPACK from spec
        # On Cirrus, this will use cray-libsci when configured as the blas/lapack provider
        blas_libs = spec["blas"].libs
        lapack_libs = spec["lapack"].libs
        scalapack_libs = spec["scalapack"].libs

        llibs.extend([
            blas_libs.ld_flags,
            lapack_libs.ld_flags,
            scalapack_libs.ld_flags,
        ])

        # Set up MPI compiler wrappers - use the MPI provider's wrappers
        fc = [spec["mpi"].mpifc]
        fcl = [spec["mpi"].mpifc]

        # OpenMP configuration
        omp_flag = self.compiler.openmp_flag
        if spec.satisfies("+openmp"):
            cpp_options.extend(["-Dsysv", "-D_OPENMP"])
            # Use OpenMP-enabled FFTW
            llibs.extend(["-ldl", spec["fftw-api:openmp"].libs.ld_flags])
            fc.append(omp_flag)
            fcl.append(omp_flag)
        else:
            llibs.append(spec["fftw-api"].libs.ld_flags)

        # HDF5 support (VASP 6.2+)
        if spec.satisfies("+hdf5"):
            cpp_options.append("-DVASP_HDF5")
            llibs.append(spec["hdf5:fortran"].libs.ld_flags)
            incs.append(spec["hdf5"].headers.include_flags)

        # Wannier90 interface
        if spec.satisfies("+wannier90"):
            cpp_options.append("-DVASP2WANNIER90")
            llibs.append(spec["wannier90"].libs.ld_flags)

        # GCC 10+ requires -fallow-argument-mismatch for some MPI Fortran interfaces
        if spec.satisfies("%gcc@10:"):
            fflags.append("-fallow-argument-mismatch")

        # Clean up the makefile.include
        # Remove any VASP_TARGET_CPU setting to let the build system determine it
        filter_file(r"^VASP_TARGET_CPU[ ]{0,}\?=.*", "", make_include)

        # Replace relevant variables in the makefile.include
        filter_file("^FFLAGS[ \t]*=.*$", f"FFLAGS = {' '.join(fflags)}", make_include)
        filter_file(r"^FFLAGS[ \t]*\+=.*$", "", make_include)
        filter_file(
            "^CPP_OPTIONS[ \t]*=.*$", f"CPP_OPTIONS = {' '.join(cpp_options)}", make_include
        )
        filter_file(r"^INCS[ \t]*\+?=.*$", f"INCS = {' '.join(incs)}", make_include)
        filter_file(r"^LLIBS[ \t]*\+?=.*$", f"LLIBS = {' '.join(llibs)}", make_include)
        filter_file(r"^LLIBS[ \t]*\+=[ ]*-.*$", "", make_include)
        filter_file("^CFLAGS[ \t]*=.*$", f"CFLAGS = {' '.join(cflags)}", make_include)
        filter_file(
            "^OBJECTS_LIB[ \t]*=.*$", f"OBJECTS_LIB = {' '.join(objects_lib)}", make_include
        )
        filter_file("^FC[ \t]*=.*$", f"FC = {' '.join(fc)}", make_include)
        filter_file("^FCL[ \t]*=.*$", f"FCL = {' '.join(fcl)}", make_include)

        # Rename to makefile.include for the build
        os.rename(make_include, "makefile.include")

    def build(self, spec, prefix):
        # VASP 6.x builds with DEPS=1 target
        # Build std (standard), gam (gamma-point only), and ncl (no complex) versions
        make("DEPS=1", "std", "gam", "ncl")

    def install(self, spec, prefix):
        install_tree("bin/", prefix.bin)
